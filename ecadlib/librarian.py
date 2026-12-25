"""One command from BOM to library: triage the BOM, fill every missing symbol and footprint, write the Altium
models and the altium365 plan, run the release check, and stop with a review list.

    python3 -m ecadlib.librarian examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints -o out/librarian \
        [--sources kicad,standard,datasheet,easyeda] [--allow PART] [--box] [--refresh [PART ...]] [--refresh-index] [--offline]

Per plan item (one per unique part), parts the triage found in a --lib library are converted from there; for
anything still missing, the sources are tried in --sources order, each filling only what is still missing:
  kicad      the official KiCad libraries on gitlab.com. A name index of kicad-symbols (KiCad 9 <Lib>.kicad_symdir/
             <Name>.kicad_sym, so derived symbols/aliases are names too) and kicad-footprints is built once from the
             GitLab tree API and cached (<cache>/kicad_library_index.json, 30 days; a build stopped by a timeout or
             HTTP 429 resumes from the cached pages after a pause of 15 min / 1 h, in which runs skip gitlab.com). A cache
             with no index starts from the copy shipped with ecadlib (assets/kicad_library_index.json.gz), not a build.
             Symbol by MPN: exact name, a name with KiCad's `x` wildcards (STM32F103C8Tx), or the MPN minus an
             ordering suffix (TPS62162DSG for TPS62162DSGR); generic connectors by value (Conn_01x04). Footprint: the BOM footprint name, the symbol's
             Footprint property, a footprint named after the MPN, or the shortest name starting with the BOM footprint.
             R/C/L/LED use Device:R/C/C_Polarized/L/LED and <Family>_SMD:<X>_<imperial>_<metric>Metric by package.
  easyeda    LCSC number (BOM, or found by MPN in triage) -> EasyEDA component JSON -> easyeda_convert -> KiCad text;
             the footprint's own STEP model is downloaded and placed on it (easyeda_3d), which gives the body height
  standard   no network, no API: chip passives and standard packages (SOT-23, SOIC-8, QFN-32 5x5 ...) built from the
             checked package table, symbols where the pinout is standard (ecadlib/stdparts.py); always after kicad
  datasheet  datasheet URL (BOM column, KiCad symbol, EasyEDA/LCSC link, LCSC pattern) + ANTHROPIC_API_KEY ->
             ecadlib.datasheet; the result is marked `verify` so release_check holds it until a person has looked (or
             --allow), unless something else agrees with the read (read_confirmed). The same goes for an EasyEDA conversion, a pinout from a family table and a KiCad symbol or
             footprint picked by a near name (ordering suffix, MPN in the name, shortest prefix). --datasheet-batch sends every part that reaches this source as one Message Batch (half price)
             after the other sources ran, then builds them; results are cached, so re-runs are free
Footprints without a KiCad STEP model get a package-shaped STEP from step_gen embedded (--box: extruded box).
Everything is converted through kicad_import into <out>/models/{SchLib,PcbLib} (plus the .kicad_mod in
<out>/models/KiCad for footprint_check). Outputs: <out>/plan.json (each item records `source`, `librarian.tried`
and the release-check result), <out>/review.{md,csv}, <out>/release_check.{md,csv}, <out>/triage.{md,csv}.
Resumable: <out>/librarian_state.json remembers finished parts (saved as the run goes, so a stopped or killed run
keeps them too); a re-run skips them unless --refresh (all, or the named parts) or their BOM line changed. --allow
PART is recorded in plan.json and survives re-runs, and so does a symbol or footprint chosen with `ecadlib resolve` (held parts: see ecadlib/resolve.py)."""
import argparse, functools, glob, gzip, hashlib, json, math, os, re, sys, time, unicodedata, zlib
from pathlib import Path

import pandas as pd

from . import __version__
from . import (altium365 as A365, altium_export as AX, altium_lib as AL, bom_triage as T, datasheet as D, easyeda_3d as E3, easyeda_convert as EC,
               footprint_gen as F, fp_share as FS, kicad_import as K, providers as P, release_check as RC, rules as RU, sexpr)
from .cliutil import part_cmd
from .fsutil import write_text_atomic
from .httpcache import CachedHTTP
from . import crosscheck as CC, holds as HL, messages as M, sheetsafe as SS
from . import fp_tidy as FT, symbol_layout as SL
from .kicad_index import DECIMAL_COMMA, DECIMAL_POINT, KiCadIndex, METRIC_TO_IMPERIAL, norm_mpn, package_of, plain_land, two_ohms, two_readings
from .order_codes import ONSEMI_CASE
from .part_words import english

TREE = "https://gitlab.com/api/v4/projects/kicad%2Flibraries%2F{repo}/repository/tree?ref=master&recursive=true&per_page=100&page={page}"
SOURCES = RU.SOURCES                             # kicad, standard, datasheet, easyeda


def build_order(sources, facts=False):
    """The order the librarian asks sources to build a part: the given order with EasyEDA moved last (Oliver
    2026-12-07). Every EasyEDA conversion is held until a person has compared it, so EasyEDA first kept parts held that
    the standard table or the datasheet read would have built (live benchmark 2026-12-07: datasheet-built parts 34/34
    right, EasyEDA's 10 held). facts=True: EasyEDA's own place keeps an "easyeda-facts" step (its datasheet link, maker,
    package for the sources after it; Run.easyeda_facts), when another source now follows it."""
    order = list(sources or ())
    if "easyeda" not in order or order[-1] == "easyeda":
        return order
    if facts:
        return [("easyeda-facts" if s == "easyeda" else s) for s in order] + ["easyeda"]
    return [s for s in order if s != "easyeda"] + ["easyeda"]
IMP2MET = {v: k for k, v in METRIC_TO_IMPERIAL.items()}
PASSIVE = {"R": ("Device:R", "Resistor_SMD:R_{}_{}Metric"), "C": ("Device:C", "Capacitor_SMD:C_{}_{}Metric"),
           "CP": ("Device:C_Polarized", None), "L": ("Device:L", "Inductor_SMD:L_{}_{}Metric"), "LED": ("Device:LED", "LED_SMD:LED_{}_{}Metric"),
           # thermistors and varistors: KiCad's own symbols, a resistor's chip land by size (KiCad has no other);
           # TH (type not said): no symbol is chosen, the part is held
           "NTC": ("Device:Thermistor_NTC", "Resistor_SMD:R_{}_{}Metric"), "PTC": ("Device:Thermistor_PTC", "Resistor_SMD:R_{}_{}Metric"),
           "VAR": ("Device:Varistor", "Resistor_SMD:R_{}_{}Metric"), "TH": (None, "Resistor_SMD:R_{}_{}Metric")}
SENSOR_KINDS = ("NTC", "PTC", "VAR", "TH")
SPECS = Path(F.__file__).with_name("package_specs")
PAD_NUMBER = re.compile(r'\(pad\s+"([^"]*)"\s+(smd|thru_hole|connect)\b')      # a .kicad_mod's copper pads


def stacked_pins(sym):
    """'3, 7 (VDD)' for each group of pins of one part that end on the same spot (KiCad stacks VDD / GND pins that way)."""
    parts = sym.get("prim_parts") or [1] * len(sym["prims"])
    at = {}
    for pr, u in zip(sym["prims"], parts):
        if pr[0] == "pin":
            dx, dy = {"left": (-1, 0), "right": (1, 0), "top": (0, 1), "bottom": (0, -1)}[pr[2]]
            at.setdefault((u, pr[3] + dx * pr[5], pr[4] + dy * pr[5]), []).append(pr[1])
    return [", ".join(dict.fromkeys(str(p["num"]) for p in ps)) + f" ({ps[0].get('name', '')})" for ps in at.values()
            if len({p["num"] for p in ps}) > 1]


# ---------------------------------------------------------------- official KiCad library name index

def _pad_area(q):
    """A table pad's area: w x h, or its polygon's box (LFPAK's mounting base, SOT-89's tab: no w or h)."""
    pts = [p for p in q.get("polygon") or [] if isinstance(p, dict)]
    if pts:
        xs, ys = [float(p.get("x") or 0) for p in pts], [float(p.get("y") or 0) for p in pts]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    return float(q.get("w") or 0) * float(q.get("h") or 0)


def drop_joined_tab(res, table_spec, st):
    """A read's tab numbered on its own but on one lead's net (stdparts.tab_joins), built from a table land that numbers
    the tab with that lead (C3D08060G: tab 3 CATHODE, TO-263-2_TabPin1 numbers it 1), or with a pin on the tab's net
    that has no lead of its own (IRFS4115: 2 DRAIN cut under the tab, TO-263-2 numbers the tab 2): the symbol's pin
    for the tab's own number has no pad left, so it goes, and the review says so. -> res (a copy when changed)."""
    from . import stdparts as SP
    from .eval.score import norm_name
    pins = (res.get("symbol") or {}).get("pins") or []
    lead = SP.tab_joins(res["spec"], [(q["num"], q["name"]) for q in pins])
    tab = str((res["spec"].get("tab") or {}).get("number"))
    table = [q for q in (table_spec.get("pad_table") or {}).get("pads") or [] if q.get("number")]
    pads = {str(q.get("number")) for q in table}
    if not lead and isinstance(res["spec"].get("tab"), dict) and table and tab not in pads:
        # the land's tab is a pin the read puts on the tab's net but places no lead for (IRFS4115: 2 DRAIN, the middle
        # lead cut under the tab; tab 4 DRAIN; KiCad's TO-263-2 numbers the tab 2)
        big = str(max(table, key=_pad_area).get("number"))
        net = {str(q["num"]): norm_name(q["name"]) for q in pins}
        if big != tab and net.get(big) and net.get(big) == net.get(tab):
            lead = big
    if not lead or tab in pads or lead not in pads:
        return res
    land_tab = str(max(table, key=_pad_area).get("number"))   # (TO-263-2 numbers it 2 though the tab joins lead 1)
    st["review"].append(f"tab: the datasheet numbers the tab {tab}, on pin {lead}'s net; the land numbers it {land_tab}, "
                        f"so the symbol has no pin {tab} (check the pin table)")
    return dict(res, symbol=dict(res["symbol"], pins=[q for q in pins if str(q["num"]) != tab]))

PACKAGE_REEL = re.compile(r"[A-Z]{0,2}T[13]G")   # onsemi: LT1G = SOT-23 on a 7" reel, lead-free; WT1G = SC-70: the
                                                  # case can differ from the KiCad symbol's: held unless it is known
PACKING = ("G4", "E4")                # TI's lead-free codes after a package code (LM358DG4)
# TI's package codes at the end of KiCad's names that mpn_decode.TI_CODES (what the datasheet reader looks for) lacks
TI_REELED = ("DCU", "DDF", "DLC", "DPV", "DPY", "DQA", "DQC", "DQX", "DSC", "DUB", "DWV", "DYA", "PAP", "PBS", "PS", "RDA",
             "RGC", "RGV", "RHD", "RHF", "RHL", "RNN", "RQF", "RSV", "RSW", "RTA", "RTQ", "RTY", "RUA", "RUE", "RUN", "RUT",
             "RUX", "RVC", "RVZ", "YBG", "YBJ", "YFP", "YMF", "YZD", "YZG", "YZT", "ZQE", "ZQW")


def reel_letter(head, rest):
    """Is `rest` (R, T or TR) written straight after the number `head` its reel, and no letter of the package's? Right
    after a package code of TI's (TPS62162DSG + R; the lone D of an SO-8 with R only) and, for TR, after a digit or a
    name's own letters (ST: LIS2MDL + TR, 1N4733A + TR). Elsewhere the same letter is another package or another pin
    order: AP7361C-12ER is the 12E with its pins the other way round, BAT54AT the SOT-523 of the BAT54A, LM35DT the
    TO-220 of the LM35D, PCA9306DCTR TI's DCT + R and not NXP's DC (audit 2026-12-23)."""
    from .mpn_decode import TI_CODES
    codes = {c for c in (*TI_CODES, *TI_REELED) if len(c) > 1} - {"NE", "NT"}                 # (those two are DIPs)
    head = head.upper()
    tail = re.search(r"[A-Z]*$", head).group(0)
    whole = rest == "T" and any(tail.endswith(c) for c in codes if len(c) > 2)     # (DDC + T is no DCT, DRG + T no RGT)
    if rest != "R" and not whole and any((tail + "T").endswith(c) for c in codes):
        return False
    if rest == "TR":
        return len(tail) != 1 or tail == "D" or bool(re.fullmatch(r"1N\d{3,4}[A-D]", head))
    return any(tail.endswith(c) for c in codes) or (rest == "R" and bool(re.search(r"\d[ABCEIMQS]{0,3}D$", head))) \
        or bool(re.fullmatch(r"CSD\d{5}[A-Z]?\d+[A-Z]?", head))                                # TI's transistors: Q3A, Q5B


def packing_suffix(mpn, nm, k, head=""):
    """Is the rest of the MPN after a KiCad name (nm[:k], nm the normalised MPN; head: the MPN as written up to the
    rest) only a packing code: the same part on a reel or lead-free? R / T / TR where they are the reel's (reel_letter;
    never LM317 + T: TO-220, never ATmega8A-P + T: -P is PDIP-28, -PT TQFP-32), G4 / E4, and the suffixes the duplicate
    check strips (-TR, /TR, -REEL7, #PBF ...). Anything else can be another variant."""
    from .dedupe import DEFAULT_SUFFIXES
    rest = nm[k:]
    head = head or str(mpn)[:len(str(mpn)) - len(rest)]
    if rest in ("R", "T", "TR") and head[-1:].isalnum():
        return reel_letter(head, rest)
    if rest in PACKING:
        return True
    return any(norm_mpn(re.sub(p, "", str(mpn), flags=re.I)) == nm[:k] for p in DEFAULT_SUFFIXES)


def number_listed(texts, mpn):
    """Does a sheet print this very part number, or it without a packing code (reel, lead-free: packing_suffix)?"""
    nm = norm_mpn(mpn)
    said = {norm_mpn(w.strip(".,;:()")) for t in texts for w in str(t or "").split()}
    return bool(nm) and (nm in said or any(nm[:k] in said and packing_suffix(mpn, nm, k) for k in range(5, len(nm))))


def no_listing(row, mpn):
    """'' unless every part search that answered for this line found no listing of its MPN (triage's "<source>: not
    found" notes) and none found it: then one line saying so, with each source's reason (another maker's listing, a
    near number), so a mistyped, obsolete or invented part number reads as that and not as a lookup that never ran."""
    notes = [n.strip() for n in re.split(r";\s+(?=[a-z_]+: )", str((row or {}).get("notes") or "")) if n.strip()]
    missed = [n for n in notes if re.match(r"[a-z_]+: not found\b", n)]
    if not missed or not mpn or (row or {}).get("src_description") or (row or {}).get("src_datasheet"):
        return ""
    names = ", ".join(n.split(":", 1)[0] for n in missed)
    why = "; ".join(m.group(1) for n in missed if (m := re.search(r"not found \((.*)\)$", n)))
    return (f"part search: no distributor lists {mpn} ({names} answered: not found"
            + (f"; {why}" if why else "") + "): check the part number; it may be mistyped, obsolete or not a real part")



# a KiCad symbol named '<Maker>_<part number>' (Inolux_IN-PI554FCH): one word of letters, then the part number
MAKER_NAMED = re.compile(r"([A-Z][A-Za-z]{2,})_([A-Za-z0-9][A-Za-z0-9.\-/]*)")

def _positions(mpn, nm):
    """(the part number, where each character of its normalised form nm stands in it): letters, digits, a decimal point or
    comma (norm_mpn keeps both). The normalised form itself where the two do not line up: one sign that becomes two letters."""
    s = str(mpn)
    raw = [i for i, c in enumerate(s) if c.isalnum() or DECIMAL_POINT.match(s, i) or DECIMAL_COMMA.match(s, i)]
    return (s, raw) if len(raw) == len(nm) else (nm, range(len(nm)))


class KiCadLibrary:
    """Name index of the official KiCad libraries (see the module docstring). Building it reads ~400 GitLab tree pages;
    each page is kept in the HTTP cache, so a build that stops (timeout, HTTP 429) resumes where it stopped. After a
    failed build, <index>.retry.json holds the next attempt back for RETRY_AFTER s (RETRY_AFTER_429 after a 429) so
    every run in between goes straight to the other sources instead of waiting on gitlab.com again."""
    PAGE_TIMEOUT = 20                          # s per tree page (the client's own timeout is 60 s)
    RETRY_AFTER, RETRY_AFTER_429 = 15 * 60, 60 * 60
    # A copy of the index made when this ecadlib was released (scripts/build_kicad_index.py). With no index of its own,
    # a run starts from it instead of reading ~400 tree pages first (about 4 minutes, and gitlab.com may answer 429):
    # it becomes the cached index, refreshed after max_age like any other. A failed build falls back on it too.
    # ECADLIB_KICAD_SNAPSHOT=0 turns it off (always build from gitlab.com; the test suite's fake gitlab needs that).
    SNAPSHOT = Path(__file__).parent / "assets" / "kicad_library_index.json.gz"

    def _snapshot(self):
        return None if os.environ.get("ECADLIB_KICAD_SNAPSHOT", "").strip().lower() in ("0", "off", "no") else self.SNAPSHOT

    def __init__(self, http, cache_file, refresh=False, max_age=30 * 86400, now=time.time):
        self.http, self.error, self.symbols, self.footprints = http, None, {}, {}
        f = Path(cache_file)
        retry = f.with_name(f.name + ".retry.json")
        wait = self._backoff(retry, now()) if not refresh else None
        if f.exists() and not refresh and (getattr(http, "offline", False) or now() - f.stat().st_mtime < max_age) \
                and self._load(f):
            pass
        elif not f.exists() and not refresh and self._seed(f):
            pass
        elif wait:
            self.error = wait
            if not (f.exists() and self._load(f)):          # a stale index beats none, the shipped one beats nothing
                self._load_snapshot()
        else:
            try:
                self.symbols = self._crawl("kicad-symbols", ".kicad_symdir", ".kicad_sym")
                self.footprints = self._crawl("kicad-footprints", ".pretty", ".kicad_mod")
                f.parent.mkdir(parents=True, exist_ok=True)
                from .fsutil import write_text_atomic   # a crash mid-write (or a second run reading it) never sees half
                write_text_atomic(f, json.dumps({"built": time.strftime("%Y-%m-%d"), "symbols": self.symbols,
                                                 "footprints": self.footprints}))
                retry.unlink(missing_ok=True)
            except IOError as e:
                self.error = str(e)
                self.symbols, self.footprints = {}, {}
                if not getattr(http, "offline", False):
                    try:
                        retry.parent.mkdir(parents=True, exist_ok=True)
                        hold = self.RETRY_AFTER_429 if "HTTP 429" in self.error else self.RETRY_AFTER
                        retry.write_text(json.dumps({"after": now() + hold, "error": self.error}), encoding="utf-8")
                    except OSError:
                        pass
                if not (f.exists() and self._load(f)):      # a stale index beats none
                    self._load_snapshot()
        self._build_norm()

    def _build_norm(self):
        self._norm, self._wild, self._fpn, self._maker_named = {}, [], [], {}
        for name, libs in self.symbols.items():
            self._norm.setdefault(norm_mpn(name), []).extend(f"{l}:{name}" for l in libs)
            m = MAKER_NAMED.fullmatch(name)
            if m and len(norm_mpn(m.group(2))) >= 6 and re.search(r"\d", m.group(2)) and re.search(r"[A-Za-z]", m.group(2)):
                # KiCad names some parts after their maker first (LED:Inolux_IN-PI554FCH, Diode:Fuxinsemi_PDS760):
                # the part number after the maker's name, kept with the maker so the part's own maker can be compared
                self._maker_named.setdefault(norm_mpn(m.group(2)), []).append((m.group(1), [f"{l}:{name}" for l in libs]))
            if re.search(r"(?<![0-9])x|x(?![0-9])", name) and re.search(r"[A-Z0-9]-?x", name) and not any(l.startswith("Connector") for l in libs):
                # a '.' between digits (or x wildcards) is kept by norm_mpn on the MPN side: 'LM1117-x.x' -> optional,
                # and two x slots take a decimal point between them: 1.5KExxA is 1.5KE6.8A, SMAJxxA SMAJ5.0A (R-FX10-3)
                flat = re.sub(r"(?<=[0-9x])\.(?=[0-9x])", "\x00", name)
                flat = re.sub(r"[^A-Za-z0-9\x00]", "", flat)
                rx = "".join(r"\.?[A-Z0-9]" if c == "x" and i and flat[i - 1] == "x" else
                             "[A-Z0-9]" if c == "x" else r"\.?" if c == "\x00" else re.escape(c.upper())
                             for i, c in enumerate(flat))
                # an x may also stand for nothing: Microchip's MCP6L01x-xOT is MCP6L01-E/OT and MCP6L01T-E/OT (the
                # x a blank or T), so MCP6L01R-E/OT fits MCP6L01Rx-xOT with that x blank. Then more than one name can
                # fit; find_symbol takes the one with the most literal characters (R-SY-1). Only where an ordering
                # letter goes: next to a '-' or '/' of the MPN (marked '|', see _marked) or at its end. A blank in
                # the middle of the name makes another part: VTL5C2 (single Vactrol) is not VTL5Cx2, the dual (R-FX20-1)
                blank = r"(?:[A-Z0-9]|(?=\|)|(?<=\|))"
                bx = r"\|?".join(r"\.?" + blank if c == "x" and i and flat[i - 1] == "x" else
                                 blank if c == "x" else r"\.?" if c == "\x00" else re.escape(c.upper())
                                 for i, c in enumerate(flat)) + r"\|?"
                lit = sum(c not in "x\x00" for c in flat)
                self._wild.append((re.compile(rx), [f"{l}:{name}" for l in libs], lit, re.compile(bx)))
        self._fpn = [(norm_mpn(n), f"{libs[0]}:{n}") for n, libs in self.footprints.items()]

    def _load_snapshot(self):
        """The index shipped with ecadlib -> True (False when this install has none or it does not read)."""
        import gzip
        try:
            snap = self._snapshot()
            if not snap:
                return False
            d = json.loads(gzip.decompress(Path(snap).read_bytes()).decode("utf-8"))
            sy, fp = d["symbols"], d["footprints"]
        except (OSError, ValueError, KeyError, TypeError, EOFError):
            return False
        if not isinstance(sy, dict) or not isinstance(fp, dict):
            return False
        self.symbols, self.footprints, self.built = sy, fp, d.get("built", "")
        return True

    def _seed(self, f):
        """No index in this cache yet: start from the shipped one and keep it as this cache's index (so it is
        refreshed from gitlab.com after max_age, not on the first run). -> True when it was used."""
        if not self._load_snapshot():
            return False
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            from .fsutil import write_text_atomic
            write_text_atomic(f, json.dumps({"built": self.built, "symbols": self.symbols, "footprints": self.footprints}))
        except OSError:
            pass                               # a read-only cache still uses it for this run
        return True

    def _load(self, f):
        """The cached index -> True; one that does not read (cut short by a crash) -> False, so it is built again
        instead of stopping every run until it is 30 days old."""
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            sy, fp = d["symbols"], d["footprints"]
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if not isinstance(sy, dict) or not isinstance(fp, dict):
            return False
        self.symbols, self.footprints = sy, fp
        return True

    @staticmethod
    def _backoff(retry, t):
        """Why the index is not fetched now (a recent failed build), or None."""
        try:
            d = json.loads(retry.read_text(encoding="utf-8"))
            after = float(d["after"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if t >= after:
            return None
        return (f"{d.get('error') or 'the last build failed'}; not retried until "
                f"{time.strftime('%H:%M', time.localtime(after))} (--refresh-index retries now)")

    def _get(self, url):
        try:
            return self.http.get(url, timeout=self.PAGE_TIMEOUT)
        except TypeError:                      # a client without a per-request timeout
            return self.http.get(url)

    def _crawl(self, repo, dsuf, fsuf):
        out = {}
        for page in range(1, 2000):
            r = self._get(TREE.format(repo=repo, page=page))
            if not r.ok:
                raise IOError(f"{repo} tree page {page}: {r.error or f'HTTP {r.status}'}")
            items = r.json()
            for it in items:
                lib, _, fn = it.get("path", "").partition("/")
                if it.get("type") == "blob" and lib.endswith(dsuf) and fn.endswith(fsuf) and "/" not in fn:
                    out.setdefault(fn[:-len(fsuf)], []).append(lib[:-len(dsuf)])
            if len(items) < 100:
                return out
        raise IOError(f"{repo}: tree listing did not end")

    @staticmethod
    def _pick(refs):
        refs = sorted(dict.fromkeys(refs))
        return refs[0], (f" (also in {', '.join(r.split(':')[0] for r in refs[1:])})" if len(refs) > 1 else "")

    def find_symbol(self, mpn):
        """MPN -> ('Lib:Name', how) or (None, None)."""
        nm = norm_mpn(mpn)
        if len(nm) < 3:
            return None, None
        if nm in self._norm:
            ref, more = self._pick(self._norm[nm])
            return ref, "exact name" + more
        tagged = self.tagged_names().get(nm)
        if tagged:                                   # Regulator_Linear:LD1117S33TR_SOT223 for LD1117S33TR: the name and
            ref, more = self._pick([r for r, _ in tagged])   # the package KiCad drew it for (src_kicad checks the
            tag = next(t for r, t in tagged if r == ref)     # tag's land against the case: package_tag_agrees)
            return ref, f"exact name + its package tag '_{tag}' (check the package)" + more
        tr = re.fullmatch(r"(.{4,}\d[A-Z]?)TR[LR]?PBF", nm)   # IR / Infineon: IRF7341 + TR (tape and reel, L / R: its
        if tr and tr.group(1) + "PBF" in self._norm:          # side) + PBF; KiCad names the lead-free part IRF7341PBF
            ref, more = self._pick(self._norm[tr.group(1) + "PBF"])
            return ref, f"name + packing suffix '{nm[len(tr.group(1)):-3]}' before PBF (tape and reel, same part)" + more
        fits = self._wild_fits(nm, mpn)
        if fits:
            best = max(lit for lit, _ in fits)
            ref, more = self._pick([r for lit, refs in fits if lit == best for r in refs])
            return ref, "name with KiCad x wildcards" + more
        mpn, raw = _positions(mpn, nm)
        for k in range(len(nm) - 1, max(5, int(len(nm) * 0.6)) - 1, -1):
            sep = raw[k] > raw[k - 1] + 1                             # a '-', '/', '(' ... right before the suffix
            if nm[:k] not in self._norm:
                continue
            if re.fullmatch(r"[13]G", nm[k:]) and nm[k - 1] == "T" and nm[:k - 1] in self._norm:
                continue                                              # onsemi's reel code cut in two: 1N4148WT1G is
                                                                      # 1N4148W (SOD-123) + T1G, never the SOD-523
                                                                      # 1N4148WT + 1G
            pack = packing_suffix(mpn, nm, k, str(mpn)[:raw[k]])      # a known packing code may be longer (IRFP460 + PBF)
            if not pack and PACKAGE_REEL.fullmatch(nm[k:]):            # onsemi's case + reel code: MMBT3904 + LT1G
                ref, more = self._pick(self._norm[nm[:k]])
                return ref, f"name + case and reel suffix '{str(mpn)[raw[k]:]}' (check the case)" + more
            if pack or len(nm) - k <= 2 or (sep and len(nm) - k <= 6):
                ref, more = self._pick(self._norm[nm[:k]])
                suffix = str(mpn)[raw[k]:]
                if pack:                                              # the same part on a reel / lead-free: nothing to check
                    return ref, f"name + packing suffix '{suffix}' (tape and reel or lead-free, same part)" + more
                return ref, f"name + ordering suffix '{suffix}' (check the variant)" + more
        from .dedupe import DEFAULT_SUFFIXES             # a packing code after a grade letter: BC847C + ',215' is
        for p in DEFAULT_SUFFIXES:                        # BC847 + C on a reel; the letter still asks for a look
            base = re.sub(p, "", str(mpn), flags=re.I)
            if base != str(mpn) and norm_mpn(base) != nm:
                ref, how = self.find_symbol(base)
                if ref:
                    return ref, f"{how} + packing code '{str(mpn)[len(base):]}'"
        # No name by the rules above: the longest KiCad name, or name with x wildcards (OPA2333xxD for OPA2333AID + R),
        # that the MPN starts with, and after it an ordering code: a packing code, one or two characters, or up to
        # seven that start with a letter and hold at most one '-' or '/' (TL072 + CDR, INA181 + A1IDBVR, CP2104 +
        # F03-GMR, M24C02-WMN + 6TP: a grade, package, temperature and reel). A digit right after a digit is the number going on
        # (another part), and a longer tail names something else (ESP32-C3 + MINI-1-N4 is a module, not the chip).
        for k in range(len(nm) - 1, 4, -1):
            head, rest, suffix = str(mpn)[:raw[k]], len(nm) - k, str(mpn)[raw[k]:]
            named = nm[:k] in self._norm
            wild = [] if named else self._wild_fits(nm[:k], head)
            if not named and not wild:
                continue
            if named:
                ref, more = self._pick(self._norm[nm[:k]])
                what = "name"
            else:
                best = max(lit for lit, _ in wild)
                ref, more = self._pick([r for lit, refs in wild if lit == best for r in refs])
                what = "name with KiCad x wildcards"
            if packing_suffix(mpn, nm, k, head):
                return ref, f"{what} + packing suffix '{suffix}' (tape and reel or lead-free, same part)" + more
            if rest <= 2 or ((nm[k].isalpha() or nm[k - 1].isalpha()) and rest <= 7 and len(re.findall(r"[^A-Za-z0-9+#]+(?=[A-Za-z0-9])", suffix)) <= 1):
                return ref, f"{what} + ordering suffix '{suffix}' (check the variant)" + more
            break                                         # the longest name it starts with does not fit: none shorter
        reel = re.sub(r"(?<=[0-9A-Za-z])T(?=-[A-Za-z0-9]{1,5}/[A-Za-z0-9]{2,3}$)", "", str(mpn))
        if reel != str(mpn):                              # Microchip's T before the dash: MCP6002T-I/SN is MCP6002-I/SN
            ref, how = self.find_symbol(reel)             # on a reel
            if ref:
                return ref, f"{how}, Microchip's reel mark T left off"
        named = getattr(self, "_maker_named", {}).get(nm, [])
        if len(named) == 1:                               # LED:Inolux_IN-PI554FCH for IN-PI554FCH: the caller compares
            maker, refs = named[0]                        # the maker's name with the part's maker (maker_named)
            ref, more = self._pick(refs)
            return ref, f"exact name after the maker's name '{maker}' (check the maker)" + more
        logic = re.match(r"(?i)(SN|MC|CD|HEF|NLV)(?=74[A-Z]{1,5}\d)", str(mpn))
        if logic:                                         # SN74HC595DR, MC74HC595ADR2G, CD74HC14M96: KiCad's 74HC595
            ref, how = self.find_symbol(str(mpn)[logic.end():])
            if ref:
                return ref, (how if "check" in how else how + " (check the variant)") + \
                    f", the logic maker's prefix '{logic.group(1).upper()}' left off"
        return None, None

    def left_open(self, name, ref, said="", drawn=""):
        """What a name read from the Value leaves open about the part, or "": KiCad has it with each output voltage too (its
        AMS1117 is the adjustable one, beside AMS1117-3.3), it stops where the symbol's name has x's (BZX84C of BZX84Cxx), or
        it is an oscillator's or a relay's and the line (said) gives no frequency or coil voltage (SG-210STF, G5LE-1).
        drawn: KiCad's own text on an oscillator can say its frequency (MAX7375AXR805) or that it has none (Si5351A)."""
        lib, _, sym = str(ref).partition(":")
        kin = sorted(n for n in self.symbols if re.fullmatch(re.escape(name) + r"-\d{1,2}\.\d{1,3}", n, re.I))
        if kin:
            return f"KiCad has {', '.join(kin[:3])} too, one for each voltage"
        if "xx" in sym:
            return f"{sym} has a code in the place of the x's" if norm_mpn(re.sub(r"x+", "", sym)) == norm_mpn(name) else ""
        if lib == "Oscillator" and not re.search(r"(?i)(?<!to )(?<![\d.])\d[\d.]* ?[kM]?Hz|\bI2C\b", f"{name} {said} {drawn}"):
            return "the line gives no frequency"
        coil = r"(?i)(?<![\d.])(?!(?:28|30) ?V)\d{1,2}(?:\.\d)? ?V(?! ?AC)|DC ?\d"           # (250VAC / 30VDC: its contacts')
        return "the line gives no coil voltage" if lib == "Relay" and not re.search(coil, f"{name} {said}") else ""

    def tagged_names(self):
        """{normalised MPN: [('Lib:Name', tag)]} for the KiCad symbols named after a part number and the package
        they are drawn for, '<MPN>_<package>' (LD1117S33TR_SOT223, ...): the tag names a package as a word
        (pin_text.package_words: SOT223, TO220, SOT23-5), and the part number holds a digit and 5+ characters. A tag
        that names no package (_Shielded, _US, _Tx) is no such name. Built once from the index."""
        got = getattr(self, "_tagged", None)
        if got is None:
            from . import pin_text as PT
            got = {}
            for name, libs in (getattr(self, "symbols", None) or {}).items():
                base, _, tag = str(name).rpartition("_")
                key = norm_mpn(base)
                if base and len(key) >= 5 and re.search(r"\d", key) and PT.package_words(tag) \
                        and re.fullmatch(r"[A-Za-z0-9-]+", tag):
                    got.setdefault(key, []).extend((f"{l}:{name}", tag) for l in libs)
            self._tagged = got
        return got

    @staticmethod
    def _marked(mpn, nm):
        """nm with '|' where the MPN had a '-' or '/' between two of its characters, and at its end: the places an
        x of a KiCad name may stand for nothing (an ordering letter left out). Without a raw MPN (or when the
        characters do not line up) only the end is marked."""
        s, raw = _positions(mpn or "", nm)
        if mpn is None:
            return nm + "|"
        return "".join(("|" if k and set(s[raw[k - 1] + 1:raw[k]]) & set("-/") else "") + c
                       for k, c in enumerate(nm)) + "|"

    def _wild_fits(self, nm, mpn=None):
        sp = self._marked(mpn, nm)
        return [(w[2] if len(w) > 2 else 0, w[1]) for w in self._wild
                if w[0].fullmatch(nm) or (len(w) > 3 and w[3].fullmatch(sp))]

    def wild_alternates(self, mpn, ref):
        """The other KiCad x-wildcard names (one ref each) the MPN fits besides ref's: an x may be a blank, so
        MCP6L01R-E/OT fits MCP6L01Rx-xOT and MCP6L01x-xOT (x = R), whose supplies are the other way round. The
        librarian compares their pinouts with ref's and holds the part when one differs (R-SY-1)."""
        name = str(ref).split(":")[-1]
        out = {}
        for _, refs in self._wild_fits(norm_mpn(mpn), mpn):
            n = refs[0].split(":")[-1]
            if n != name:
                out.setdefault(n, sorted(refs)[0])
        return sorted(out.values())

    def generic_connector(self, value):
        for n in (value, f"{value}_Odd_Even"):
            libs = [l for l in self.symbols.get(n, []) if l == "Connector_Generic"]
            if libs and re.fullmatch(r"Conn_\d\dx\d\d.*", n):
                return f"{libs[0]}:{n}", f"generic connector symbol by value {value}"
        return None, None

    def footprint(self, ref):
        if not ref:
            return None
        lib, _, name = ref.rpartition(":")
        libs = self.footprints.get(name, [])
        return f"{lib}:{name}" if lib in libs else f"{libs[0]}:{name}" if libs and not lib else None

    def footprint_now(self, cell, kind=None):
        """KiCad's land of today for a footprint cell with a name it has given up ('R_0805_HandSoldering') or, for a
        resistor, with EAGLE's name for the same body and holes ('0207/10'): stdparts.kicad_name_now. None otherwise."""
        from .stdparts import kicad_name_now
        name = kicad_name_now(cell, kind, self.footprints)
        return f"{self.footprints[name][0]}:{name}" if name else None

    def footprint_by_mpn(self, mpn):
        nm = norm_mpn(re.sub(r"\(.*", "", str(mpn)))
        if not re.search(r"\d", nm):           # a part number has digits; 'onsemi' is in OnSemi_ECH8 as a maker's name
            return None
        hits = sorted((len(n), ref) for n, ref in self._fpn if len(nm) >= 6 and nm in n)
        bare = unpad(re.sub(r"\(.*", "", str(mpn).upper()))
        flat = norm_mpn(bare)
        if not hits and len(flat) >= 6 and re.search(r"-\d+[A-Z]", bare):     # KiCad zero-pads the pin count:
            hits = sorted((len(n), f"{libs[0]}:{n}") for n, libs in self.footprints.items()   # DF13-2P is a whole
                          if "-0" in n and flat in {norm_mpn(unpad(t)) for t in n.split("_")})   # token of
        return hits[0][1] if hits else None                                                # Hirose_DF13-02P_...

    def same_number_land(self, ref, load):
        """KiCad's other land with the part number of land `ref` in its name and with other pads, and what differs
        ('Inductor_SMD:L_CommonModeChoke_Bourns_SRF1260 (other pad numbers)' beside L_Bourns_SRF1260), or None. The
        number is the one land_named_after reads; KiCad's own variants (LAND_VARIANT_NAME) are left out. load(ref) ->
        .kicad_mod text; a land that cannot be read is named too: nobody can say that its pads are the same."""
        number = lambda n: re.sub(r"[^A-Z0-9]", "", next((t for t in n.split("_") if _pn_token(t)), "").upper())
        name = str(ref).split(":")[-1]
        for n, libs in sorted(self.footprints.items() if number(name) else ()):
            if n == name or number(n) != number(name) or libs[0].startswith("Package_") or LAND_VARIANT_NAME.search(n):
                continue
            try:
                same, why = lands_agree(load(ref), load(f"{libs[0]}:{n}"), holes=True)
            except Exception:
                same, why = False, "its file could not be read: run again with a network connection"
            if not same:
                return f"{libs[0]}:{n} ({why})"
        return None

    def footprint_by_maker_number(self, mpn, makers):
        """The one KiCad footprint named '<Maker>_<MPN>' for a short all-digit MPN (3 to 6 digits, too short for
        footprint_by_mpn / footprint_by_series): Keystone 1042 -> BatteryHolder_Keystone_1042_1x18650. The MPN must be
        a whole '_' token right after the maker's name, not followed by another all-digit token (Lumberg_1503_02 is
        '1503 02'), and every maker the BOM or the part search names (makers) must be that maker (providers.
        same_maker). A token that is a range of the maker's numbers holds the MPN too (in_number_range: 5001 is in
        TestPoint_Keystone_5000-5004_Miniature). None when no maker is named, another maker's land has the number, or several lands fit."""
        num = str(mpn or "").strip()
        ours = [m for m in makers or () if str(m or "").strip()]
        if not re.fullmatch(r"\d{3,6}", num) or not ours:
            return None
        hits = set()
        for name, libs in self.footprints.items():
            toks = name.split("_")
            for i in range(1, len(toks)):
                if (toks[i] == num or in_number_range(num, toks[i])) and re.fullmatch(r"[A-Za-z][A-Za-z-]+", toks[i - 1]) \
                        and not (i + 1 < len(toks) and toks[i + 1].isdigit()):
                    if all(P.same_maker(toks[i - 1], m) for m in ours):
                        hits.add(f"{libs[0]}:{name}")
                    else:
                        return None                        # another maker's land with this number: no guess
        hits = {h for h in hits if not LAND_VARIANT_NAME.search(h)}
        return hits.pop() if len(hits) == 1 else None

    def footprint_by_series(self, mpn, stem_ok=False):
        """The one KiCad footprint named after this part's series, by a whole '_' token of its name: Molex 0532610471 ->
        Molex_PicoBlade_53261-0471_..., USB4105-GF-A -> ..._GCT_USB4105-xx-A_... ('xx' stands for any code),
        SRN4018-100M -> L_Bourns-SRN4018, S2B-PH-K-S(LF)(SN) -> JST_PH_S2B-PH-K_... (a hyphenated series name and then
        the maker's ordering code after a '-'). None when no name or several names fit (a guess: held for a look)."""
        raw = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
        if len(re.sub(r"[^A-Z0-9]", "", raw)) < 5:
            return None
        hits, by_order = set(), {}
        for m, padded in ((raw, ""), (unpad(raw), "both" if unpad(raw) != raw else "names")):   # and once with
            self._series_hits(m, padded, stem_ok, hits, by_order)   # KiCad's zero-padded pin counts read as plain
                                                                    # ones (DF13-02P = DF13-2P)
        hits = {h for h in hits if not LAND_VARIANT_NAME.search(h)}
        if not hits:                                              # an exact name first; the ordering-code rule after
            for n in sorted(by_order, reverse=True):
                hits = {h for h in by_order[n] if not LAND_VARIANT_NAME.search(h)}
                if hits:
                    break
        return hits.pop() if len(hits) == 1 else None

    def _series_hits(self, m, padded, stem_ok, hits, by_order):
        """footprint_by_series' matching of the upper-case MPN m into hits / by_order. padded: every name token is
        compared with the leading zeros of its pin-count fields dropped (unpad), m already so; 'names': only the
        tokens that unpad changes (m is the plain MPN, the rest was read by the plain pass)."""
        flat = re.sub(r"[^A-Z0-9]", "", m).lstrip("0")
        parts = [p for p in re.split(r"[-./]", m) if p]
        stem = next((("-".join(parts[:i + 1])) for i in range(len(parts))
                     if re.search(r"[A-Z]", "-".join(parts[:i + 1])) and re.search(r"\d", "-".join(parts[:i + 1]))
                     and len(re.sub(r"[^A-Z0-9]", "", "-".join(parts[:i + 1]))) >= 5), None)
        for name, libs in self.footprints.items():
            for t in [next((t for t in name.split("_") if _pn_token(t)), "")]:   # the part it is named after,
                                                                  # not a later cell or size (..._BS-07-A1BJ001_CR2032)
                if padded:
                    t, was = unpad(t), t
                    if t == was and padded == "names":
                        continue                       # nothing dropped on either side: the plain pass read it
                if len(t) < 5 or not re.search(r"\d", t) or (not re.search(r"[A-Za-z]", t) and len(re.sub(r"\D", "", t)) < 7):
                    continue                           # a size or pitch ('1x04', '3.2x2.5mm'), not a part number
                bits = re.split(r"(x{2,})", re.sub(r"[^A-Za-z0-9]", "", t))
                fixed = "".join(c for c in bits if not re.fullmatch(r"x{2,}", c))
                wild = len(fixed) != len(re.sub(r"[^A-Za-z0-9]", "", t))
                if wild and (len(fixed) < 5 or not re.search(r"[A-Za-z]", fixed)):
                    continue                           # '101xx', '03xxS': too little fixed text to name a part
                rx = "".join(f"[A-Z0-9]{{{len(c)}}}" if re.fullmatch(r"x{2,}", c) else re.escape(c.upper()) for c in bits)
                full = re.fullmatch(rx, flat) or (not wild and rx[:1] == "0" and re.fullmatch(rx.lstrip("0"), flat))
                by_stem = stem_ok and stem and stem in {t.upper(), coil_series(t)} | set(t.upper().split("-")[1:2]) \
                    and not re.search(r"(?i)CommonMode|Choke|Coupled|Array", name)   # a 2-pad inductor's series
                ordered = not wild and "-" in t and re.search(r"[A-Za-z]", t) and len(fixed) >= 6 \
                    and m.startswith(t.upper() + "-")             # JST S2B-PH-K + '-S(LF)(SN)': its ordering code
                series = re.sub(r"(?i)-\d+Pin$", "", t)           # KiCad's 'ABM3-2Pin': the ABM3 series, 2 pads
                ordered = ordered or (series != t and re.search(r"[A-Za-z]", series) and re.search(r"\d", series)
                                      and len(re.sub(r"[^A-Za-z0-9]", "", series)) >= 4 and m.startswith(series.upper() + "-"))
                if full or by_stem:
                    hits.add(f"{libs[0]}:{name}")
                elif ordered:                                     # the longest series name that starts the MPN:
                    by_order.setdefault(len(series if series != t else t), set()).add(f"{libs[0]}:{name}")   # B10B-ZR-SM4-TF, not B10B-ZR

    def series_lands(self, mpn, maker, kind="", series_word=None):
        """KiCad's maker-named two-pad inductor lands (Inductor_SMD, L_<Maker>_<series>) that are this part's series'
        land, found from the MPN, the maker and the part search's device package code only, never from a datasheet
        read -> ['Lib:Name'] (at most 3). They only CHECK a read's land (Run.series_land_agrees); choosing a land stays
        with footprint_by_series. A land matches when the MPN starts with its series token, KiCad's lower-case 'x'
        standing for any one character ('NR-30xx': NR3015T2R2M; 'XxL4020': XFL4020-102MEB), no digit follows it in the
        MPN (NR30151... is another number), and the land's maker is the part's (the BOM's or the part search's).
        2026-12-01. Since 2026-12-09 also the lands of every other library named after the series
        (named_series_lands: switches, relays, trimmers, oscillators ...; kind: the part's description, series_word:
        see there), after these."""
        hits = self._inductor_series(mpn, maker)
        return hits + [r for r in self.named_series_lands(mpn, maker, kind, series_word) if r not in hits]

    def named_series_lands(self, mpn, maker, kind="", series_word=None):
        """The KiCad lands of any library named after this part's series, found from the MPN, the maker and the
        part's description only, never from a datasheet read -> ['Lib:Name'] (at most 3, the longest series name
        only). Like series_lands they only CHECK a read's land pad for pad, never choose one; and since a series name
        says nothing about the variant, the caller confirms only when EVERY land returned is the read's land. Name
        forms (series_name_form), a lower-case 'x' in a part-number token standing for one character:
          maker      a token naming the part's maker, then the series: SW_SPST_Omron_B3FS-100xP for B3FS-1000P,
                     Potentiometer_Bourns_TC33X_Vertical for TC33X-2-103E, Relay_SPDT_Omron_G5V-1 for G5V-1-DC5,
                     Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm for SG-210STF (KiCad's '-4Pin' is the pad count,
                     which the pad comparison checks); no digit may follow the series in the MPN. Or a series of six
                     or more capital letters, the MPN going on with a digit (Panasonic_EVQPUL_EVQPUC: EVQ-PUL02K)
          whole      no maker named: the token is the MPN's whole first word (SW_SPST_PTS645Sx43SMTR92 for
                     PTS645SM43SMTR92 LFS)
          stem       no maker named: a stem of six or more characters with no 'x', the MPN going on with a letter
                     (SW_SPST_TL3342 for TL3342F160QG/TR), only on a land of the part's own kind (KIND_LIBS: a
                     switch's on Button_Switch_*, by the part's description)
          type       series_word given (a function of the series letters and the land: True when the part's own PDF
                     and KiCad's land both print '<letters> series'): KiCad's 'NR-40xx' for NRS4018T100MDGJ, one type
                     letter between the series letters and KiCad's size digits
        Common-mode chokes, coupled and array lands and KiCad's variants of a land (HandSoldering ...) are left out.
        2026-12-09."""
        raw = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
        flat, at = "", []
        for i, c in enumerate(raw):
            if c.isalnum():
                flat += c
                at.append(i)
        if len(flat) < 5:
            return []
        mk = _maker_key(maker)
        what = kind_libs(kind)
        found = {}
        for ref, lib, toks, keys, firsts in self._series_names():
            mi = next((i for i, k in enumerate(keys) if k and _maker_keys_match(mk, k)), None)
            for i, t in enumerate(toks):
                if i == mi or firsts[i] not in (flat[0], "X"):
                    continue                            # (every form matches from the MPN's first character)
                n = series_name_form(t, raw, flat, at, mi is not None and i > mi, any(lib.startswith(k) for k in what),
                                     series_word and (lambda w, ref=ref: series_word(w, ref)))
                if n:
                    found[ref] = max(found.get(ref, 0), n)
        top = max(found.values(), default=0)
        hits = sorted(r for r, n in found.items() if n == top)
        return hits if len(hits) <= 3 else []

    def _series_names(self):
        """named_series_lands' view of the footprint index, made once: [(ref, library, name tokens, each token's maker
        key or '', each token's first letter or digit upper case)], KiCad's land variants, chokes and arrays left out."""
        got = getattr(self, "_series_idx", None)
        if got is None or got[0] is not self.footprints:
            rows = []
            for name, libs in self.footprints.items():
                if LAND_VARIANT_NAME.search(name) or re.search(r"(?i)CommonMode|Choke|Coupled|Array", name):
                    continue
                toks = name.split("_")
                rows.append((f"{libs[0]}:{name}", libs[0], toks,
                             [_maker_key(t) if re.fullmatch(r"[A-Za-z][A-Za-z-]*[A-Za-z]", t) else "" for t in toks],
                             [re.sub(r"[^A-Za-z0-9]", "", t)[:1].upper() for t in toks]))
            self._series_idx = (self.footprints, rows)
        return self._series_idx[1]

    def _inductor_series(self, mpn, maker):
        """series_lands' Inductor_SMD 'L_<Maker>_<series>' lands (as before 2026-12-09), and since 2026-12-07 the lands
        of every other library that are named after the part's maker and its type (maker_lands: Relay_SPDT_Omron_G5V-1
        for G5V-1-DC5), by that method's stricter rule."""
        mk = _maker_key(maker)
        raw = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
        flat, at = "", []
        for i, c in enumerate(raw):
            if c.isalnum():
                flat += c
                at.append(i)
        hits = []
        for name, libs in sorted(self.footprints.items()) if len(mk) >= 3 else ():
            if "Inductor_SMD" not in libs or LAND_VARIANT_NAME.search(name) or \
                    re.search(r"(?i)CommonMode|Choke|Coupled|Array", name):
                continue
            m = re.match(r"L_([A-Za-z]+(?:-[A-Z][a-z]+)?)[_-](.+)$", name)
            if not m or not _same_maker(mk, _maker_key(m.group(1))):
                continue
            token = m.group(2).split("_")[0]
            pat = re.sub(r"[^A-Za-z0-9]", "", token)
            fixed = re.sub(r"x", "", pat)
            series = len(fixed) >= 4 and re.search(r"[A-Z]", fixed) and re.search(r"\d", fixed)
            rx = "".join("[A-Z0-9]" if c == "x" else re.escape(c.upper()) for c in pat)
            g = re.match(rx, flat) if series else None
            if g and not (g.end() < len(flat) and raw[at[g.end() - 1] + 1:at[g.end() - 1] + 2].isdigit()):
                hits.append(f"Inductor_SMD:{name}")
        hits = hits if len(hits) <= 3 else []
        return hits + [r for r in self.maker_lands(mpn, maker) if r not in hits]

    def _lands_of(self, maker):
        """[(Lib:Name, the name's '_' tokens after its maker)] of the lands named after this maker (maker_tokens),
        outside the generic packages (Package_*: named after no maker's part) and the variants of a plain land. A
        token is the maker when it is the maker's name (the same letters: PhoenixContact) or one of its names as
        providers.same_maker knows them (Phoenix for Phoenix Contact, TE, SeikoEpson for Epson; KiCad's 'Wuerth' as
        'Wurth'), never by its first letters alone, and never when it is a word KiCad names a kind of part or land by
        (KICAD_KIND_WORDS: 'LED' is no LED Engin's, 'Crystal' no Crystal Clear Technology's; review 2026-12-09 F3)."""
        mk, known, out = _maker_key(maker), {}, []
        if not str(maker or "").strip():
            return out
        if self.__dict__.get("_by_maker", (None,))[0] is not self.footprints:
            self._by_maker = (self.footprints, {})     # one pass over the index for a maker, not for each part
        kept = self._by_maker[1]
        if str(maker) in kept:
            return kept[str(maker)]
        plain = lambda s: re.sub(r"(?i)(u)e", r"\1", str(s))   # Wuerth / Würth (as _maker_key reads both)

        def same(tok):
            if tok not in known:
                key = _maker_key(tok)
                known[tok] = bool(re.search(r"[A-Za-z]{2}", tok)) and key not in KICAD_KIND_WORDS and (
                    key == mk and not re.search(r"\d", tok) or     # (a token with digits is a type: CK605 is no C&K)
                    P.same_maker(tok, maker) or P.same_maker(plain(tok), plain(maker)))
            return known[tok]
        for name, libs in sorted(self.footprints.items()):
            if LAND_VARIANT_NAME.search(name) or libs[0].startswith("Package_"):
                continue
            after = maker_tokens(name, same)
            if after:
                out.append((f"{libs[0]}:{name}", after))
        kept[str(maker)] = out
        return out

    def maker_lands(self, mpn, maker):
        """KiCad's lands named after a maker and one of its types (Relay_SPDT_Omron_G5V-1, Potentiometer_Bourns_3296W_
        Vertical, Crystal_SMD_SeikoEpson_FA128-4Pin_2.0x1.6mm, RotaryEncoder_Bourns_Vertical_PEC12R-3x17F-Sxxxx) that
        are this part's, found from the MPN and the maker only, never from a datasheet read -> ['Lib:Name'] (at most
        3, else none). The land's maker must be the part's (the BOM's or the part search's). The MPN must be the land's
        type (its first part-number token after the maker, KiCad's lower-case 'x' any one character, a '-4Pin' pad
        count aside, pin-count zeros as unpad reads them), or that type and then an ordering code after a '-', '/',
        '.' or a space: 'G5V-1' + '-DC5'. A letter or digit that runs on makes another type (G5V-1 is not G5V-12 or
        G5V-1A), and a land whose type is longer than the MPN is another part's (S2B-ZR is not S2B-ZR-SM4A-TF). Of two
        types that both start the MPN the longer is the part's (G6K-2P-Y, not G6K-2P). An inductor's land keeps its
        own rule (series_lands). Like those, these lands only CHECK what a read gives (series_land_check, Run.
        kicad_land_adopted): the name alone never releases one."""
        raw = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
        best = {}
        for ref, after in self._lands_of(maker) if len(re.sub(r"[^A-Z0-9]", "", raw)) >= 4 else ():
            if ref.startswith("Inductor_SMD:"):
                continue
            tok = re.sub(r"(?i)-\d+Pin$", "", next((t for t in after if _pn_token(t)), ""))
            for typ, m in {(tok, raw), (unpad(tok), unpad(raw))}:
                pat = re.sub(r"[^A-Za-z0-9]", "", typ)
                fixed = re.sub(r"x", "", pat)
                if len(fixed) < 4 or not re.search(r"[A-Z]", fixed) or not re.search(r"\d", fixed):
                    continue                           # a size, a bare number or a word: too little to name a part
                flat = [(i, c) for i, c in enumerate(m) if c.isalnum()]
                rx = "".join("[A-Z0-9]" if c == "x" else re.escape(c.upper()) for c in pat)
                g = re.match(rx, "".join(c for _, c in flat))
                if g and (g.end() == len(flat) or flat[g.end()][0] > flat[g.end() - 1][0] + 1):
                    best.setdefault(len(fixed), set()).add(ref)   # (the next character of the MPN: after a separator)
        hits = sorted(best[max(best)]) if best else []
        return hits if len(hits) <= 3 else []

    def type_lands(self, lines, maker, cut=None):
        """KiCad's lands named after the type that this maker's own document prints beside a part's order number: a
        Phoenix Contact 1984617 is 'PT 1,5/2-3,5-H' on its datasheet's ordering line, and KiCad names
        TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal after that type. lines: the printed lines that
        hold the order number, each the texts set on it (order_lines) -> ['Lib:Name'] (at most 3), found without a
        datasheet read. The land's maker must be the part's, and its whole type must stand on such a line as a name of
        its own (type_in_text: 'MKDS 1,5/ 2' is not found inside 'MKDS 1,5/ 2-5,08', a 2-way type not inside a 12-way
        one), and its line must not go on, past a spaced dash or into the next texts, with the rest of a longer type
        KiCad has a land for ('MKDS 1,5/ 2 - 5,08', or '5,08' in a cell of its own: neither type; review 2 N1). When
        the lines name more than one type KiCad has a land for, none is taken; a name that only goes on, after a space,
        where a shorter one stops ('... -H THR') is the one type. They only CHECK what a read gives, as maker_lands'.
        cut: a set, given, gets the lands returned whose type stands where its cell may wrap before a last part it
        does not show (Run.kicad_land_adopted then asks the longer types' lands): the type ends its text, and nothing
        set under it says otherwise (no place known, or a piece of a name under it: 'EX'). A type with more after it
        in its text, or with nothing or the next row under it, is printed whole (review 2 N5)."""
        rows = [list(x) for x in lines or ()]
        kinds = {}
        for ref, after in self._lands_of(maker) if any(rows) else ():
            runs = type_runs(after)
            if runs:                                   # (a series' name alone, 'AK300', is not a type)
                kinds.setdefault(runs, []).append(ref)
        runs_of = lambda s: [x.upper() for x in re.findall(r"[^\W_]+", name_text(s))]
        found = {}
        for runs, refs in kinds.items():
            at, more = set(), None
            for li, row in enumerate(rows):
                for j, t in enumerate(row):
                    for i in type_in_text(runs, t, row[j - 1] if j else "", row[j + 1] if j + 1 < len(row) else ""):
                        if more is None:               # the rest of each longer type of the maker's
                            more = [r[len(runs):] for r in kinds if len(r) > len(runs) and r[:len(runs)] == runs]
                        rest = runs_of(name_text(t)[i:])[len(runs):]
                        on = rest + [x for u in row[j + 1:] for x in runs_of(u)]
                        if not any(tuple(on[:len(m)]) == m for m in more):
                            at.add((li, j, i, not rest))
            if at:
                found[runs] = (refs, at)
        if not found:
            return []
        top = max(found, key=len)
        spots = lambda at: {a[:3] for a in at}
        if any(runs != top[:len(runs)] or not spots(at) <= spots(found[top][1]) for runs, (_, at) in found.items()):
            return []                                  # two types on the order number's lines: not chosen between
        refs, at = found[top]
        if len(refs) > 3:
            return []
        if cut is not None and any(ends and _may_wrap(rows[li][j]) for li, j, _, ends in at):
            cut.update(refs)
        return refs

    def longer_types(self, ref, maker):
        """The maker's lands (_lands_of) whose type is this land's type and more (type_runs: MKDS-1,5-2-5.08 of
        MKDS-1,5-2, PTSM-0,5-2-2.5-H-THR of PTSM-0,5-2-2.5-H) -> ['Lib:Name']: what a type printed in a cell that
        wraps before its last part may also be, its line beside the order number giving only the shorter name
        (review 2026-12-09 F1). [] for a land that names no type."""
        lands = self._lands_of(maker)
        runs = next((type_runs(after) for r, after in lands if r == ref), None)
        if not runs:
            return []
        return [r for r, after in lands if r != ref and len(type_runs(after) or ()) > len(runs) and
                type_runs(after)[:len(runs)] == runs]

    def footprint_by_prefix(self, name):
        hits = sorted((len(n), f"{libs[0]}:{n}") for n, libs in self.footprints.items() if name and n.startswith(name + "_"))
        return hits[0][1] if hits else None


# ---------------------------------------------------------------- helpers
def in_number_range(num, token):
    """A KiCad name's token '5000-5004' is a range of a maker's catalogue numbers (one land, five colours) that holds
    num: both ends with num's digit count, the low one first and at most nine apart. A series and its pin code
    (WAGO_233-502, Molex 53261-0471) is no range."""
    m = re.fullmatch(r"(\d{4,6})-(\d{4,6})", str(token or ""))
    return bool(m) and len(m.group(1)) == len(m.group(2)) == len(str(num)) and str(num).isdigit() and \
        0 < int(m.group(2)) - int(m.group(1)) <= 9 and int(m.group(1)) <= int(num) <= int(m.group(2))


def _pn_token(t):
    """A footprint name token that can be a part number: digits, 5+ characters, not a size or pitch ('1x04',
    '3.2x2.5mm', 'P1.25mm', and a bare '3.5mm' as in Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal)."""
    return len(t) >= 5 and bool(re.search(r"\d", t)) and not re.fullmatch(r"(?i)\d+x\d+.*|[\d.]+x[\d.]+mm.*|P[\d.]+mm|"
                                                                        r"W[\d.]+mm|D[\d.]+mm|L[\d.]+mm|H[\d.]+mm|"
                                                                        r"[\d.]+mm", t)


# A pin-count field: a run of digits between a '-' and an upper-case letter, 'DF13-02P-1.25DSA'. KiCad zero-pads it where
# the maker's part number may not (Hirose DF13-2P-1.25DSA is KiCad's Hirose_DF13-02P-1.25DSA). Upper case only, so a
# KiCad 'xx' wildcard after the digits is not taken for the letter.
PIN_FIELD = re.compile(r"(?<=-)0+(?=[1-9]\d*[A-Z])")


def unpad(s):
    """s with the leading zeros of its pin-count fields dropped (PIN_FIELD): 'DF13-02P-1.25DSA' -> 'DF13-2P-1.25DSA'.
    Only zeros go: DF13-2P stays apart from DF13-12P and DF13-20P, and every other character must still match."""
    return PIN_FIELD.sub("", str(s or ""))


def _maker_key(maker):
    """A maker's name for comparing with a KiCad land's maker token: letters only, lower case, 'ue' / 'ü' as 'u'
    (Wurth Elektronik / Wuerth, Taiyo Yuden / Taiyo-Yuden)."""
    s = unicodedata.normalize("NFKD", str(maker or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s).replace("ue", "u")


def _same_maker(a, b):
    """One maker key starts the other ('wurth' / 'wurthelektronik', 'bourns' / 'bournsinc'), 3 letters at least."""
    return min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a))


def _maker_keys_match(mk, tk):
    """A KiCad land name's maker token (key tk, _maker_key) names the maker whose key is mk: _same_maker, or one ends
    the other with five letters at least (KiCad's 'SeikoEpson' for Epson)."""
    return _same_maker(mk, tk) or (min(len(mk), len(tk)) >= 5 and (tk.endswith(mk) or mk.endswith(tk)))


# The kinds of part whose KiCad library a bare series stem (named_series_lands, 'stem') may be looked for in: a word of
# the part's description -> the library names' starts. Exactly one kind must be named.
KIND_LIBS = ((r"\bSWITCH|\bTACT", ("Button_Switch",)), (r"\bRELAY", ("Relay",)),
             (r"POTENTIOMETER|TRIMMER|\bTRIM\b", ("Potentiometer",)),
             (r"CRYSTAL|\bXTAL|OSCILLATOR|\bOSC\b|RESONATOR", ("Crystal", "Oscillator")),
             (r"INDUCTOR|\bIND\b", ("Inductor",)), (r"\bCONN\b|CONNECTOR|\bHEADER", ("Connector",)))


def kind_libs(kind):
    """The KiCad library starts (KIND_LIBS) of the one kind of part the description names, else ()."""
    t = str(kind or "").upper()
    got = [libs for rx, libs in KIND_LIBS if re.search(rx, t)]
    return got[0] if len(got) == 1 else ()


def series_name_form(token, raw, flat, at, after_maker, kind_ok, said=None):
    """How a KiCad land name's token names the part's series (KiCadLibrary.named_series_lands) -> the number of fixed
    characters it matches (the longer, the surer), or 0. raw: the MPN's first word, upper case; flat: its letters and
    digits; at: their places in raw; after_maker: the token comes after a token naming the part's maker; kind_ok: the
    land's library is the part's kind; said: the 'type' form's series-word test (None: not asked)."""
    tok = re.sub(r"(?i)-\d+Pin$", "", str(token or ""))   # KiCad's '-4Pin' is the pad count, compared pad for pad
    word = after_maker and re.fullmatch(r"[A-Z]{6,}", tok)
    if not (_pn_token(tok) or word) or re.search(r"[a-wyz]", tok):
        return 0                                          # a size or pitch ('1x02', '2.5x2.0mm'), a word; a token with
    pat = re.sub(r"[^A-Za-z0-9]", "", tok)                # lower-case letters ('iCE40', 'h0.85mm') is no part number
    fixed = pat.replace("x", "").upper()
    letter, digit = re.search(r"[A-Z]", fixed), re.search(r"\d", fixed)

    def after(end):                                       # the MPN's character after the first end letters/digits
        return raw[at[end - 1] + 1:at[end - 1] + 2] if 0 < end < len(flat) else ""
    g = re.match("".join("[A-Z0-9]" if c == "x" else re.escape(c.upper()) for c in pat), flat)
    if g:
        nxt = after(g.end())
        if after_maker and len(fixed) >= 4 and letter and digit and not nxt.isdigit():
            return len(fixed)                             # maker: SW_SPST_Omron_B3FS-100xP
        if word and nxt.isdigit():
            return len(fixed)                             # maker, a letters-only series: Panasonic_EVQPUL_EVQPUC
        if g.end() == len(flat) and len(fixed) >= 6 and letter and digit:
            return len(fixed)                             # whole: SW_SPST_PTS645Sx43SMTR92
        if kind_ok and "x" not in pat and len(fixed) >= 6 and letter and digit and nxt.isalpha():
            return len(fixed)                             # stem: SW_SPST_TL3342 for a switch
    m = re.fullmatch(r"([A-Z]{2,})-(\d{2,})(x+)", tok)
    if after_maker and said and m:                        # type: NR-40xx for NRS4018 when both print 'NR series'
        s, d, x = m.groups()
        g = re.match(re.escape(s) + "[A-Z]" + re.escape(d) + "[A-Z0-9]" * len(x), flat)
        if g and not after(g.end()).isdigit() and said(s):
            return len(s) + len(d)
    return 0


# The words KiCad names a kind of part or land by, in its library and land names (_maker_key's letters): never a
# maker's name in a land's name, whatever maker starts with the same word (LED Engin, Crystal Clear Technology, Power
# Integrations; review 2026-12-09 F3: LED_*, Crystal_*, Relay_*, Fuse_*, Jack_* and Diode_Bridge_* lands were taken
# for those makers' own)
KICAD_KIND_WORDS = frozenset(
    "antenna audio banana barreljack battery batteryholder beeper bridge button buzzer cable capacitor card choke "
    "coaxial coil connector converter crystal current diode display encoder fan ferrite fiducial filter fuse fuseholder "
    "gauge header heatsink holder idcheader inductor jack jumper keyboard lamp laser led lightpipe magneticbuzzer "
    "microphone module motor motors mounting mountinghole nettie opto optodevice oscillator package pin pinheader "
    "pinsocket plug polarity potentiometer power pressure receptacle relay resistor resonator rotary rotaryencoder "
    "sensor shield shielding socket solderjumper solderwire speaker switch symbol terminal terminalblock testpoint "
    "thermistor transformer transistor trimmer valve varistor video voltage wire".split())


def maker_tokens(name, same):
    """The '_' tokens of a KiCad land's name after the one that is its maker (same(token) says so): ['PT-1,5-2-3.5-H',
    '1x02', 'P3.50mm', 'Horizontal'] of TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal, ['G5V-1'] of
    Relay_SPDT_Omron_G5V-1. A maker and a type joined by a '-' count too (Relay_SPST_RAYEX-L90B: ['L90B']; the type has
    a digit, a maker's second word has none: Taiyo-Yuden). None when no token is the maker."""
    toks = str(name).split("_")
    for i, t in enumerate(toks):
        head, _, rest = t.partition("-")
        if rest and re.search(r"\d", rest) and same(head):
            return [rest] + toks[i + 1:]
        if same(t):
            return toks[i + 1:]
    return None


# the tokens of a KiCad land's name that say its layout, not its type: rows x pins ('1x02', '2x05', '1x02-1MP'), the
# pitch ('P3.50mm'), a size ('2.0x1.6mm', '5.0mm') and how the part stands
LAYOUT_TOKEN = re.compile(r"(?i)\d+x\d+(?:-\d*MP)?|P\d[\d.]*mm|[\d.]+(?:x[\d.]+)*mm|Horizontal|Vertical|\d+-?Degree")


def type_runs(after):
    """A maker-named land's type (its '_' tokens after the maker, maker_tokens, up to the first layout token) as its
    runs of letters and digits, upper case: PT 1 5 2 3 5 H of PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal -> (run, ...),
    or None when they are no type (fewer than three runs, a digit first, no digit: a series' name alone, 'AK300')."""
    stop = next((i for i, t in enumerate(after) if LAYOUT_TOKEN.fullmatch(t)), len(after))
    runs = tuple(r.upper() for r in re.findall(r"[A-Za-z0-9]+", "_".join(after[:stop])))
    return runs if len(runs) >= 3 and re.search(r"[A-Z]", runs[0]) and any(r.isdigit() for r in runs) else None
# what stands between two parts of a type name as its maker writes it: one of - , . / (KiCad's '-' or '_'), with at
# most one space after it ('PT 1,5/ 2-5,0-H')
_NAME_JOIN = re.compile(r"[-,./] ?")
# How a PDF's text layer may set the characters a type name is joined by, each as the plain one: a hyphen set
# unbreakable (U+2011), as a minus (U+2212), an en dash or a soft hyphen is a '-' (review 2026-12-09 F1: 'MKDS 1,5/
# 2<U+2011>5,08' was read as the 5.00 mm type 'MKDS 1,5/ 2' and its land released for a 5.08 mm part), and so is the
# mark pdfium gives a hyphen that ends a printed line after a letter (U+FFFE, 0x02 in older pdfium; review 2 N1:
# 'MSTBA 2,5/ 2-G-' wrapped before '5,08' read 'MSTBA 2,5/ 2-G<U+FFFE>' and named the 5.00 mm land), a space of any
# width is a space, and a character of no width (zero-width space, joiner, byte-order mark) is none
_NAME_CHARS = {**dict.fromkeys(map(ord, "\u00ad\u2010\u2011\u2012\u2013\u2014\u2015\u2043\u2212\u02d7\u207b\u208b"
                                        "\ufe58\ufe63\uff0d\u2e3a\u2e3b\ufffe\x02"), "-"),
               **dict.fromkeys(map(ord, "\u2044\u2215\uff0f"), "/"), **dict.fromkeys(map(ord, "\uff0c\ufe50\u201a"), ","),
               **dict.fromkeys(map(ord, "\uff0e\ufe52\u2024"), "."), **dict.fromkeys(map(ord, "\uff0b\ufe62"), "+"),
               **dict.fromkeys(map(ord, "\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
                                        "\u2008\u2009\u200a\u202f\u205f\u3000\t"), " "),
               **dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u180e"), None)}


def name_text(text):
    """A text of a PDF's text layer with the characters a type name is set in made plain (_NAME_CHARS)."""
    return str(text or "").translate(_NAME_CHARS)


# A name goes on past where it seems to stop (type_in_text): a join and then (spaces and) a letter or digit ('-5,08',
# '/ 2'); spaces and then a join right before a letter or digit ('MKDS 1,5/ 2 -5,08': pdfium sets a gap of 2 to 6 pt
# as one space; review 2 N1); a join that ends the text, spaces before it or not (the cell wrapped); any character but
# a space (name_text's: a control character such as 0x1E is none), a join, a closing mark, a stop or a footnote mark
# ('PT 1,5/2-3,5-H)', '... -H; 1984617', '... -H*'): one the text layer gives for a join it could not read (U+FFFD,
# a private-use glyph, '_', '~', a middle dot; review 2 N1)
_GOES_ON = re.compile(r"[-,./+]\s*[^\W_]|\s+[-,./+][^\W_]|\s*[-,./+]\s*$|[^ \-,./+\"')\]}\u2019\u201d\u00bb;:*!?]")
# A text that is a piece of a name and nothing more: a join, then runs of letters or digits joined as a maker joins
# them ('-5,08', '- 5,08', '-LR'). '-40 °C ... 105 °C', '/ 250 pcs', '+105 °C' and a lone dash (an empty cell) are none
_NAME_PIECE = re.compile(r"[-,./+] ?[^\W_]+(?:[-,./] ?[^\W_]+)*")
# ... and with no join before it ('EX', '5,08'): what a cell that wraps may set on its next line ('PT 1,5/3-3,5-H',
# the next row's type, is no such piece: a plain space between its runs)
_NAME_PART = re.compile(r"[^\W_]+(?:[-,./] ?[^\W_]+)*")
TOUCH = 3.0     # text heights: a text farther from a type name than this, on its printed line, is a cell of its own


class _PlacedText(str):
    """A text of a printed line as order_lines gives it, and how it sits among the texts around it: gap_before /
    gap_after, the room to the text before / after it on its line in its own text heights (None at the line's ends),
    and below, the text set under it in its column on the next printed line within two text heights ('' when none).
    A plain text knows none of it (None): there a text beside a name is taken as touching it, and a cell as one that
    may wrap (review 2 N5)."""
    gap_before = gap_after = below = None


def _may_wrap(text):
    """A text that ends with a type name (KiCadLibrary.type_lands) may be a cell that wraps before the type's last
    part: unless order_lines says what is set under it and that is nothing, or no piece of a name (_NAME_PART: the next
    row's 'PT 1,5/3-3,5-H' is none; 'EX' is one)."""
    below = getattr(text, "below", None)
    return below is None or bool(_NAME_PART.fullmatch(name_text(below).strip()))


def type_in_text(runs, text, before="", after=""):
    """Where a type name stands in a text as a name of its own -> [character offset in name_text(text)]. runs: the
    name's runs of letters and digits, upper case (PT 1 5 2 3 5 H for KiCad's 'PT-1,5-2-3.5-H'): the text must give
    the same runs in a row, joined as a maker joins a name (_NAME_JOIN, any dash as a '-': name_text; a plain space
    only after a run of letters: 'PT 1,5', 'H THR', never between two table cells '2  3.5'), and the name must not go
    on before or after ('MKDS 1,5/ 2' inside 'MKDS 1,5/ 2-5,08' is another type; a word after a space, 'BK', is not
    part of it; _GOES_ON: a join that ends the text, 'MKDS 1,5/ 2-' where the cell wrapped, goes on where it cannot
    be read). Nor may it go on into the texts around it (before, after: the texts beside it on its printed line; a
    _PlacedText says how far they are, a text farther than TOUCH is another cell): a name that ends its text goes on
    when the next text is a piece of a name ('MKDS 1,5/ 2' then '-5,08': one name set as two texts; _NAME_PIECE, so a
    cell '-40 °C' or '-' is no such piece) or when its cell goes on, on the next line, with a join and more ('-LR'
    set under it: the first fixer's open risk, review 2 #6); one that starts its text comes from the text before when
    that ends on a letter or digit and a '-' or '/' ('FK-' then 'MKDS 1,5/ 2'; 'Order No.' and 'block,' are no
    joins), or when the text starts with a join and the text before ends on a letter or digit ('FK' then '- MKDS ...';
    a dash with nothing before it is a bullet). None of them is found."""
    t = name_text(text)
    toks = [(m.group(0).upper(), m.start(), m.end()) for m in re.finditer(r"[^\W_]+", t)]   # (a run of letters or
    out, n = [], len(runs)                                                                    # digits of any script)
    near = lambda gap: gap is None or gap <= TOUCH                    # (where nothing says how far: as touching)
    lead = name_text(before).rstrip() if near(getattr(text, "gap_before", None)) else ""
    goes = near(getattr(text, "gap_after", None)) and _NAME_PIECE.fullmatch(name_text(after).strip())
    under = name_text(getattr(text, "below", None)).strip()
    for i in range(len(toks) - n + 1 if n else 0):
        if tuple(x[0] for x in toks[i:i + n]) != tuple(runs):
            continue
        gaps = [(t[toks[k][2]:toks[k + 1][1]], toks[k][0]) for k in range(i, i + n - 1)]
        if not all(_NAME_JOIN.fullmatch(g) or (g == " " and was.isalpha()) for g, was in gaps):
            continue
        head, tail = t[:toks[i][1]], t[toks[i + n - 1][2]:]
        if re.search(r"[-,./+]$", head) or _GOES_ON.match(tail):
            continue                                  # a piece of a longer name (or of one going on past its text)
        if not tail.strip() and (goes or re.match(r"[-,./+][^\W_]", under)):
            continue                                  # ... going on in the next text of its line, or under it
        if re.fullmatch(r"\s*[-,./+] ?", head) and re.search(r"[^\W_]$", lead) or \
                not head.strip() and re.search(r"[^\W_][-/]$", lead):
            continue                                  # ... or coming from the text before
        out.append(toks[i][1])
    return out


def order_lines(pdf_bytes, number):
    """The printed lines of a PDF's text layer that hold an order number ('1984617', also set as '19 84 61 7') ->
    [[text, ...]]: each line's texts as they are set (land_text.placed_runs: one text per stretch with no wide gap,
    so a table's cells stay apart), each a _PlacedText that says how far the texts beside it are and what is set
    under it (_placed_line). [] for a part number that is not 6 to 12 digits and nothing else: only such a number says
    nothing of the type by itself, and the maker's document is where the type stands beside it."""
    from . import land_text as LT
    digits = re.sub(r"\s", "", str(number or ""))
    if not re.fullmatch(r"\d{6,12}", digits) or not pdf_bytes:
        return []
    rx = re.compile(r"(?<![0-9A-Za-z])" + r"[  ]?".join(digits) + r"(?![0-9A-Za-z])")
    out = []
    for _, runs in sorted(LT.placed_runs(pdf_bytes).items()):
        lines = LT._page_lines(runs)
        for k, (_, line) in enumerate(lines):
            if any(rx.search(str(r[2])) for r in line):
                out.append(_placed_line(lines, k))
    return out


def _placed_line(lines, k):
    """Printed line k of a page (land_text._page_lines: its lines, the lowest first) -> its texts as _PlacedText: the
    room to the texts beside each, and the text set under each in its column (the most of it under the text) on the
    nearest line below within two text heights."""
    from . import land_text as LT
    y, line = lines[k]
    ext = [LT._extent(r) for r in line]
    out = []
    for j, r in enumerate(line):
        t, size = _PlacedText(str(r[2])), float(r[3] or 1.0)
        t.gap_before = (ext[j][0] - ext[j - 1][1]) / size if j else None
        t.gap_after = (ext[j + 1][0] - ext[j][1]) / size if j + 1 < len(line) else None
        t.below = ""
        for y2, under in reversed(lines[:k]):
            if y - y2 > 2.0 * size:
                break
            over = [(min(ext[j][1], e[1]) - max(ext[j][0], e[0]), str(u[2])) for u, e in
                    ((u, LT._extent(u)) for u in under)]
            over = [o for o in over if o[0] > 0]
            if over:
                t.below = max(over)[1]
                break
        out.append(t)
    return out


# KiCad's variant of the plain land of the same part, for another way to make the board (round holes in place of slots,
# pads made longer for rework: JAE_WP7B-S034VA1-R8000_Longpads_...)
LAND_VARIANT_NAME = re.compile(r"HandSolder|ThermalVias|TopVias|Circular(?:Mounting)?Holes|Long-?Pads|_Pad\d|Mask", re.I)
POLARIZED_SYMBOL = "Capacitor_Polarized"   # the Library Ref of every polarized capacitor (pin 1 = +)
FERRITE_SYMBOL = "Ferrite_Bead"            # the Library Ref of every ferrite bead (not the inductor's shared one)
SHARED_REFS = {*AX.GENERIC_SYMBOL.values(), POLARIZED_SYMBOL, FERRITE_SYMBOL}
SHARED_KINDS = ("R", "C", "CP", "L")       # parts whose Library Ref is the generic symbol (altium_export.GENERIC_SYMBOL)
PART_PARAMS = {"mpn", "lcsc", "manufacturer", "manufacturer part number", "datasheet", "footprint"}


PASSIVE_FOLDERS = ("Resistors", "Capacitors", "Inductors", "Crystals", "Thermistors", "Varistors")
ACTIVE_PIN = re.compile(r"(?i)^(VCC|VDD|V\+|OUT|OUTPUT|CLK|EN|OE|E/D|ST|STBY|TRI)\b")   # an oscillator, not a crystal


def shared_symbol(sym):
    """A symbol every R / C / L of the library shares: no footprint model (a 0402 link would win over each DbLib row's
    [Footprint Ref], so a 0805 part compiled with the 0402 footprint) and none of one part's parameters."""
    return dict(sym, footprint=None, params=[(k, v) for k, v in sym.get("params") or [] if str(k).lower() not in PART_PARAMS])


def _where(e):
    """' at datasheet.py:742 in to_spec' for a bug (TypeError, KeyError ...) so a report names the line; nothing for
    the errors a source raises on purpose (no datasheet, HTTP, held)."""
    if not isinstance(e, (TypeError, KeyError, AttributeError, IndexError, ZeroDivisionError, UnboundLocalError)):
        return ""
    import traceback
    fr = [f for f in traceback.extract_tb(e.__traceback__) if "ecadlib" in f.filename.replace("\\", "/")]
    return f" at {Path(fr[-1].filename).name}:{fr[-1].lineno} in {fr[-1].name}" if fr else ""


def is_passive_part(item, ln=None):
    """R / C / L / ferrite bead / crystal: every pin is Passive, whatever the source's symbol says (an EasyEDA pin
    typed 1 = Input made Altium warn 'Nets containing floating input pins' on every resistor)."""
    if ln is None and (item.get("librarian") or {}).get("passive"):
        return True                            # decided from the BOM line when built (R5): the KiCad export has no line
    folder = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    ref = re.match(r"[A-Z]+", str((ln or {}).get("designator") or "").upper())
    return folder in PASSIVE_FOLDERS or bool(ref and ref.group(0) in ("R", "C", "L", "FB", "Y"))


def quiet_two_pin(sym):
    """A two-pin passive (R / C / L / ferrite bead / crystal) shows no pin names or numbers, whatever the source drew
    (Oliver's rule, as the standard symbols): a crystal's "1"/"2" or "OSC1"/"OSC2" ran over each other in its narrow body."""
    pins = [pr[1] for pr in sym.get("prims") or [] if pr[0] == "pin" and not pr[1].get("hidden")]
    if len(pins) != 2 or len({p["num"] for p in pins}) != 2:
        return sym
    prims = [(pr[0], dict(pr[1], show_name=False, show_num=False), *pr[2:]) if pr[0] == "pin" and not pr[1].get("hidden")
             else pr for pr in sym["prims"]]
    return dict(sym, prims=prims)


def category_designator(sym, folder):
    """The part's category letter for a symbol its source calls U? (EasyEDA draws crystals, transistors ... as U?):
    a crystal filed under Crystals is Y?. A source's own non-U letter (X? for a crystal) is kept."""
    pre = re.match(r"[A-Z]*", str(sym.get("designator") or "").upper()).group(0)
    ref = RU.CAT_REF.get(str(folder or "").rstrip("/").rsplit("/", 1)[-1])
    return dict(sym, designator=ref + "?") if ref and ref != "U" and pre in ("", "U", "IC") else sym


def passive_pins(sym):
    """sym with every pin Passive; unchanged when a pin looks like an oscillator's supply / output / enable."""
    pins = [pr[1] for pr in sym.get("prims") or [] if pr[0] == "pin"]
    if not pins or any(ACTIVE_PIN.match(str(p.get("name") or "")) for p in pins):
        return sym
    prims = [(pr[0], dict(pr[1], type="passive"), *pr[2:]) if pr[0] == "pin" else pr for pr in sym["prims"]]
    return dict(sym, prims=prims)


def house_symbol(sym, st, applied=None):
    """The librarian's rules for any source's symbol (altium_lib dict), as put_sym writes it: the category's designator,
    no pin names or numbers on a two-pin passive, every pin Passive on a passive part. st: {passive, folder}. The
    KiCad export applies the same to a symbol it takes again from the source (kicad_export.house_rules); applied: a
    set that gets the rules that changed something ("designator", "quiet", "passive")."""
    applied = set() if applied is None else applied
    for rule, fn, when in (("designator", lambda s: category_designator(s, st.get("folder")), lambda s: True),
                           ("quiet", quiet_two_pin, lambda s: st.get("passive") or
                            re.match(r"(FB|[RCLYX])\??$", str(s.get("designator") or "").upper())),
                           ("passive", passive_pins, lambda s: st.get("passive"))):
        if when(sym):
            new = fn(sym)
            if new is not sym:
                applied.add(rule)
            sym = new
    return sym


def _hold_lost_copper(st, name, notes):
    """kicad_import dropped copper it has no Altium layer for (B.Cu graphics, inner copper): the .PcbLib lacks copper
    the KiCad footprint has, so the part is held for a person (a net tie's bottom bridge, an antenna's ground)."""
    held = K.lost_copper_hold(name, notes)
    if held:
        st.setdefault("verify", []).append(held)


def own_symbol_ref(item, ln, search=""):
    """One shared symbol per kind: a polarized capacitor never takes the plain capacitor's file, nor a ferrite bead the
    inductor's. Sets item's Library Ref to its own shared one (every run, a resumed part too) -> the ref."""
    kind, ref = passive_kind(item, ln, search), item["symbol"]["ref"]
    if kind == "CP" and ref == AX.GENERIC_SYMBOL["Capacitors"]:
        ref = item["symbol"]["ref"] = POLARIZED_SYMBOL
    elif kind == "L" and ref == AX.GENERIC_SYMBOL["Inductors"] and Run.ferrite(item, ln, search):
        ref = item["symbol"]["ref"] = FERRITE_SYMBOL
    elif kind is None and ref in AX.GENERIC_SYMBOL.values() and not item.get("generic_hold"):
        ref = item["symbol"]["ref"] = AL.lib_name(item["name"])   # a common-mode choke, an array: four pins of its own,
        if str(item.get("comment") or "").strip() == "=Value" and not str(_par(item).get("Value") or "").strip():
            item["comment"] = _mpn_of(item) or item["comment"]    # never in the file every two-pin inductor shares. With
    return ref                                                    # no Value to show, its part number is what is shown


def crossed_symbols(items, old, state):
    """The parts to build again because the symbol file plain parts share (Inductor.SchLib) holds, or is used by, a part
    with pins of its own (own_symbol_ref) and another part uses it or is about to: before 2026-12-23 the second choke
    of a list, and any plain inductor after it, had the first one's pins. Such a part alone on its file is kept as it
    was built."""
    generic, users = set(AX.GENERIC_SYMBOL.values()), {}
    for it in items:
        rec, was = (state.get(it["name"]) or {}).get("symbol") or {}, (old.get(it["name"]) or {}).get("symbol") or {}
        built = was.get("ref") if rec.get("file") and was.get("file") == rec["file"] else None
        now = it["symbol"]["ref"]
        for ref in {built, now} & generic:
            users.setdefault(ref, []).append((it["name"], built == ref and now not in SHARED_REFS))
    return {n for u in users.values() if len(u) > 1 and any(own for _, own in u) for n, _ in u}


def _mpn_of(item):
    """The item's part number as written, or "" (none, or a placeholder such as 'N/A')."""
    from .bom_triage import placeholder_mpn
    mpn = str(_par(item).get("Manufacturer Part Number", "") or "").strip()
    return "" if placeholder_mpn(mpn) else mpn


def passive_kind(item, ln=None, search=""):
    """R / C / CP / L / LED for a part that takes the generic passive symbol and a chip land by package, else None.
    The description decides too: a part it calls an array, a common-mode choke, 4-terminal or RGB is not a two-pin
    passive (None: it is looked up by its part number like any other part), and a capacitor it calls tantalum /
    polymer / electrolytic is polarized whatever its part number is.
    Review 2026-11-23 (1.1, 1.12): every cell of the BOM line is read, not only the Description (the Value, the
    LibRef, the footprint cell, EAGLE's Device and the cells of columns the reader does not map: line 'other_cells').
    A resistor or capacitor with NO part number is a generic passive only when its Value and Description are
    understood whole (stdparts.generic_passive_hold); else item['generic_hold'] says which word held it (the release
    check shows it) and the part is no generic passive. A capacitor WITH a part number is the unpolarized 'C' only
    when something says ceramic (an MLCC code reads the number, or the line names a ceramic dielectric).
    search is the part search's description of the part: an array, a common-mode choke, a trimmer or an LED that only
    it names is one (2026-12-22: 'RES ARRAY 4 RES 10K OHM 1206' was built as one 1206 resistor).
    Round 2 (I8): KiCad's own chip land name in the footprint cell ('C_1206_3216Metric') counts as the BOM saying
    unpolarized, but a word that says polarized from ANY source beats it: the Value, the Description, any other cell, a
    header ('Polarized: yes') and the part search ('CAP TANT')."""
    from . import mpn_decode as MD, stdparts as SP
    from .bom_triage import placeholder_mpn
    cat, fp = item["folder"].split("/")[-1], item["footprint"].get("kicad") or item["footprint"]["ref"] or ""
    desc = " ".join(dict.fromkeys(str(x) for x in (item.get("description"), (ln or {}).get("description")) if x))
    par = _par(item)
    mpn = "" if placeholder_mpn(par.get("Manufacturer Part Number", "")) else str(par.get("Manufacturer Part Number", "") or "").strip()
    value = str((ln or {}).get("value") or par.get("Value") or "")
    own = [str(item["footprint"].get(k) or "") for k in ("kicad", "bom_ref", "ref")]   # the item's own footprint text
    from .bom_triage import line_cells, said_cells   # the footprint cell, the LibRef and every unmapped cell; a bare
    cells = said_cells(ln or {}) + own               # yes / number is read with its header ('Polarized: yes', round 2 I10)
    counted = said_cells(ln or {}, admin=False) + own    # round 3 (B3): a Function / Notes column says what the part is
    by_role = line_cells(ln or {})                       # for: its words that count elements are not the part's
    if not mpn and cells[0] and cells[0] not in own and any(own):
        cells[0] = counted[0] = ""           # a no-MPN item is paired with a line by its value (_line_for): of two
        by_role = [c for c in by_role if c[0] != "footprint"]   # 10k lines, '0603' and '0603 8P4R', each item reads its
        #                                                         own footprint text
    code = MD.decode(mpn) if mpn else None
    ceramic = "C" in ((code or {}).get("kind"), SP.mpn_size(mpn, par.get("Manufacturer"))[0])      # ('4.7uF tant' on a Murata GRM: no
    polar = cat == "Capacitors" and bool(                                                           # word makes it one: made_of_clash)
        fp.startswith("CP_") or SP.polar_size_prefix(cells[0], *own)     # ('CP1206', 'cp0805': round 3, A1)
        or not ceramic and SP.says_polarized(desc, value, *cells) or SP.says_polarized(SP.cap_words(search))
        or (mpn and SP.POLAR_CAP.match(SP._norm(mpn))) or (code and code["kind"] == "CP"))
    if ln is not None:                       # decided from the BOM line; a caller with no line keeps what it decided
        hold = None if mpn or polar else SP.generic_passive_hold(cat, value, desc, own, by_role) or (   # (round 3: each
            cat in ("Resistors", "Capacitors") and MD.two_ratings(ln, cat[0]) or None)      # cell is read by what its column is: stdparts.cell_hold)
        said = next((t for t in (value, desc, *cells) if SP.says_polarized(t)), "") if polar and not mpn else ""
        if said:                             # 'C1, 10uF tantalum, 1206': the word that makes it a polarized part
            hold = (f"the BOM line says {SP.polar_word(said)!r} ({said.strip()[:60]!r}): a "
                    "capacitor with a + side is not a generic chip of its value and size; give its part number")
        if hold:
            item["generic_hold"] = hold
        else:
            item.pop("generic_hold", None)
    if item.get("generic_hold") and not mpn and not polar:
        return None
    if cat in ("Resistors", "Capacitors", "Inductors", "Diodes") and SP.multi_terminal(
            desc, value, *counted, search, plain=cat == "Resistors" and (not mpn or SP.mpn_size(mpn)[0] == "R")):
        return None                          # (search too: 'CMC 370MA 2LN' on a line that says only its part number is a
        #                                      common-mode choke, never KiCad's two-pin inductor on a four-pad land)
    if cat in ("Thermistors", "Varistors"):  # altium_export.sensor_folder filed it: NTC / PTC / VAR, TH (type unsaid)
        kind = SP.sensor_kind((item.get("description"), (ln or {}).get("value"), (ln or {}).get("description"), search),
                              _par(item).get("Manufacturer Part Number", ""), (ln or {}).get("designator", ""))
        return kind if kind in ("NTC", "PTC", "VAR") and SP.SENSOR_FOLDER[kind] == cat else "TH" if cat == "Thermistors" else None
    if cat == "Resistors":
        return "R"
    if cat == "Capacitors":                  # polarized by its land, any cell of its line or its part number's series
        if polar:                            # (KEMET T491, AVX TAJ, Panasonic EEE ...)
            return "CP"
        if mpn and not (code and code["kind"] == "C") and SP.mpn_size(mpn, par.get("Manufacturer", ""))[0] != "C" \
                and not SP.says_unpolarized(desc, value, SP.cap_words(search), *cells):
            return None                      # a part number no MLCC code reads, nothing says ceramic: not known to be
        return "C"                           # unpolarized, so no generic capacitor (stdparts.resolve says why). Round 3
        #                                      (A8): KiCad's chip land name alone ('C_1206_3216Metric') does not say so
    if cat == "Inductors":
        return "L"
    if cat == "Diodes" and (fp.startswith("LED_") or SP.says_led(item.get("description")) or SP.says_led(search)):
        return "LED"
    return None


def kicad_params(mpn, shared, kicad=True):
    """The parameters a symbol converted from a KiCad library carries: the MPN (not on one every R / C / L shares) and,
    from KiCad's own libraries, the CC-BY-SA credit, so an .IntLib compiled from the .SchLib keeps it."""
    return ([] if shared or not mpn else [("MPN", mpn)]) + ([("Library Credit", K.KICAD_CREDIT)] if kicad else [])


def _first_up(s):
    """'mounting hole (MountingHole_3.2mm_M3)' -> 'Mounting hole (MountingHole_3.2mm_M3)': str.capitalize() lowercased the land."""
    return s[:1].upper() + s[1:]


def _par(item):
    return {p["name"]: p["value"] for p in item.get("parameters", [])}


def _set_par(item, k, v):
    item["parameters"] = [p for p in item["parameters"] if p["name"] != k] + [{"name": k, "value": v}]
    item["cleared"] = [c for c in item.get("cleared", []) if c != k]


def _name_key(s):
    """A footprint name as the library stores it, for comparing: a BOM footprint Altium can't store ('6.25卫星轴')
    compares as the '_' name the plan gave it (altium_export._safe_name), never stops the run."""
    from .altium_export import _safe_name
    return _safe_name(s, [])


def _line_key(ln):
    """What a BOM line is found by: its MPN, else ('N/A' is none: planned without one, altium_export) its value."""
    mpn = "" if T.placeholder_mpn(ln.get("mpn")) else ln.get("mpn")
    return (mpn, "") if mpn else ("", ln.get("value", ""))


def _item_key(item):
    """_line_key of the lines a plan item was made from."""
    par = _par(item)
    mpn = par.get("Manufacturer Part Number", "")
    return (mpn, "") if mpn else ("", par.get("Value", ""))


def _line_for(item, lines, rows):
    """The BOM line (and its triage row) a part is built from, of the lines the plan made it from (altium365.plan:
    made_from): the one spelt as the part is, then the one whose footprint is the part's, then a fitted one over a DNP
    one (R5 DNP and R1 share the MPN). Audit 2026-12-22: it was looked for by its value in the whole BOM, so a 10uF
    line without a footprint was built, and released, on the 0603 land of another 10uF line, and in a BOM with no Value
    column a part found no line at all (its Type 'tantalum' was never read)."""
    key, fp = _item_key(item), item.get("footprint") or {}
    want = {_name_key(str(x).split(":")[-1]) for x in (fp.get("kicad"), fp.get("bom_ref"), fp.get("ref")) if x}
    best, score = ({}, {}), None
    for ln, row in zip(lines, rows):
        fps = {_name_key(str(x).split(" ")[0].split(":")[-1]) for x in (ln.get("footprint"), row.get("local_footprint")) if x}
        s = (_line_key(ln) == key, bool(fps & want), not ln.get("dnp") and not str(row.get("status") or "").startswith("dnp"))
        if score is None or s > score:
            best, score = (ln, row), s
    return best


def _other_lines(ln, lines, rows, told=None):
    """[[line, row]] of a part's lines that say something no line before them says (first ln, the one it is built from): an
    empty cell says nothing, nor do a designator, a quantity, a link and a column on how a part is bought, but for a remark that says which
    part it is (remark_clash; all of it counts for a connector without a part number: connectors.told). They go along as ln["other_lines"], and line_clashes asks each. told:
    {_looked_up_by: what an earlier run's part search said}."""
    from . import connectors
    from .bom_triage import admin_header, other_cells
    from .part_kinds import asks_for, statement

    def says(x):
        cells = [(k, x.get(k)) for k in ("mpn", "value", "footprint", "manufacturer", "description", "lcsc", "libref")]
        cells += [(f"column {h}", v) for h, v in other_cells(x).items() if not admin_header(h) or asks_for(v) or statement(v, h)]
        cells += connectors.told(x) if ln.get("row") else []
        return {(k, " ".join(str(v).split()).casefold()) for k, v in cells if str(v or "").strip()}
    heard, out = says(ln), []
    for x, row in zip(lines, rows):
        mine = says(x)
        if x is not ln and mine - heard:
            heard |= mine
            last = (told or {}).get(_looked_up_by(x))
            out.append([_said(x), _said(_last_answer({"searched": last}, x, row)[0] if last else row)])
    return out


def sensor_hold(st, item, ln, row, kind):
    """Holds for a thermistor or varistor the line does not settle: a thermistor whose type (NTC or PTC) nothing
    says (no symbol is chosen), or a line whose words, part number or part search call it both a thermistor and a
    varistor (a resistor-shaped part built as either could be wrong), or both an NTC and a PTC."""
    from . import stdparts as SP
    mpn = _par(item).get("Manufacturer Part Number", "")
    line = ((item.get("description"), ln.get("value"), ln.get("description"), row.get("src_description")), mpn, ln.get("designator", ""))
    said = SP.sensor_kind(*line)
    both = f"part kind: the line's words, part number {mpn or '(none)'} or part search say both %s: check which part it is"
    if kind == "TH" and {"NTC", "PTC"} <= SP.sensors_said(*line):
        st["verify"].append(both % "NTC and PTC")
    elif kind == "TH":
        st["verify"].append("thermistor: NTC or PTC is not said by the line, its part number or the part search; "
                            "write it in the description")
    elif said == "conflict" and str(item.get("folder") or "").rsplit("/", 1)[-1] in ("Resistors", "Thermistors", "Varistors", "Misc"):
        st["verify"].append(both % "thermistor and varistor")
    elif kind in ("NTC", "PTC", "VAR") and said not in (None, kind):
        st["verify"].append(f"part kind: filed as {SP.SENSOR_SYMBOL[kind]} but the part search says {said}: check which part it is")


def chip_size_clash(st, item, ln, row=None):
    """'footprint: ...' when the land built is a chip size and the BOM's description, value or package column names another
    one (footprint C_0402_1005Metric, description 'CAP CER 0.1UF 50V X7R 0603'): a copy-paste slip in one of the two, so
    a person says which. Every land whose source names it is read (_named_land: KiCad's, the standard table's, the
    person's own library's), never an EasyEDA number (easyeda:C1206 is no size). A text naming two sizes holds only when
    neither is the land's ('0805/1206' on an 0402). A Value that is only a number ('1210', a 1210 ohm resistor) is a
    value, not a size.
    A fuse's land read from its datasheet with the generic two-pin symbol in place of a pin list (two_pad_symbol) has
    no size to compare: a size the BOM's description or value, or the part search's package or description (row: its
    listing; a Mouser row has no package), names holds it (review 2026-12-07: nothing but the read and the PDF's own
    printed land numbers stands behind such a land; second review 2026-12-09: the description was never read)."""
    from . import stdparts as SP
    from .bom_triage import package_cells
    fp, sym = st.get("footprint") or {}, st.get("symbol") or {}
    src, built = str(fp.get("origin") or fp.get("source") or ""), _named_land(fp)     # (origin: _land_source)
    have = SP.chip_size(built, strict=True) if built else None
    generic = str(sym.get("origin") or sym.get("source") or "")
    generic = generic.split(":", 1)[-1] if src.startswith("datasheet:") and generic in \
        {f"standard:{k}" for k in TWO_PAD_SYMBOLS} else ""
    if (not have or str(have).startswith("conflict")) and not generic:
        return None
    texts = [("description", ln.get("description")), ("description", item.get("description")), ("value", ln.get("value"))]
    texts += [(f"column {h!r}", cell) for h, cell in package_cells(ln)]
    if generic:
        texts += [("search", st.get("search_case")), ("search description", (row or {}).get("src_description"))]
    for label, text in texts:
        text = str(text or "").strip()
        if not text or label == "value" and re.fullmatch(r"\d+", text):
            continue
        said = SP.chip_size(text) or ((SP._chip_dims(text) or SP.chip_size(text, strict=True, kind=st.get("kind")))      # (Size: 3.2x1.6mm,
                                      if label.startswith("column") else None)                                          # Package: 0603R)
        if said and str(said).startswith("conflict"):
            named = set(re.findall(r"(?<![\d.])(0201|0402|0603|0805|1008|1206|1210|1812|2010|2512)(?![\d.])", text))
            said = None if have in named or not named else "/".join(sorted(named))
        if said and generic:
            who = {"search": "the part search package", "search description": "the part search description"}.get(
                label, "the BOM " + label)
            return (f"footprint: the land was built from the datasheet read (with the generic {generic} symbol), which "
                    f"names no size, but {who} says {said} ({text!r}): check that the land is a {said}'s")
        if said and said != have:
            return (f"footprint: the land built is {have} ({built}) but the BOM {label} says {said} "
                    f"({text!r}): check which size the part is")
    if generic:
        return None
    if st.get("kind") in SENSOR_KINDS:          # a thermistor / varistor series' own size code (NCP15 is an 0402)
        mpn = _par(item).get("Manufacturer Part Number", "")
        size = SP.sensor_size(mpn)
        if size and size != have:
            return (f"footprint: the land built is {have} ({built}) but the part number {mpn} is an {size}: "
                    f"check which size the part is")
    return None


# IC families that name one outline kind: a text naming another kind than the land built names another package
_FAMILY_KIND = {"SOIC": "SO", "SO": "SO", "SOP": "SO", "TSSOP": "TSSOP", "HTSSOP": "TSSOP", "MSOP": "MSOP",
                "VSSOP": "MSOP", "SSOP": "SSOP", "QSOP": "QSOP", "TSOP": "TSOP", "LQFP": "QFP", "TQFP": "QFP",
                "QFP": "QFP", "PQFP": "QFP", "DIP": "DIP", "PDIP": "DIP", "SPDIP": "DIP"}
# no-lead outlines, DigiKey's spellings too (16-VFQFN, 48-UFQFN, 10-XFDFN): pin count and a stated body compared
_FAMILY_KIND.update({f: "QFN" for f in ("QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN", "LQFN", "VFQFN", "WFQFN",
                                        "UFQFN", "XQFN", "UFQFPN", "LFCSP")})
_FAMILY_KIND.update({f: "DFN" for f in ("DFN", "TDFN", "WDFN", "UDFN", "VDFN", "XDFN", "WFDFN", "XFDFN", "UFDFN",
                                        "SON", "VSON", "WSON", "USON", "X2SON")})
_TANT_IMPERIAL = {"1206": "3216", "1411": "3528", "2312": "6032", "2917": "7343"}


def _families_named(text):
    """(outline kind, pin count, body width or None, body (w, l) or None) for each IC family a text names: '8-TSSOP',
    'SOIC-8', '48LQFP', '8-SOIC (0.209", 5.30mm Width)', 'TSSOP-20_4.4x6.5mm', '16QFN 4x4', 'VQFN-16-1EP_3x3mm'."""
    from . import stdparts as SP
    fams = "|".join(sorted(_FAMILY_KIND, key=len, reverse=True))
    out = []
    t = str(text or "")
    for m in re.finditer(rf"(?<![A-Za-z0-9.])(?:(\d{{1,3}})-?({fams})|({fams})[-_ ]?(\d{{1,3}}))(W)?(?![A-Za-z0-9])", t, re.I):
        fam = (m.group(2) or m.group(3)).upper()
        pins = int(m.group(1) or m.group(4))
        kind = _FAMILY_KIND[fam]
        a = SP._free_attrs(f"{'QFN' if kind == 'QFN' else 'DFN' if kind == 'DFN' else fam}-{pins}"
                           f"{t[m.end():m.end() + 60]}") or {}
        body = a.get("body") if a.get("body") and a["body"][0] <= 30 else None
        raw = re.match(r"[^,;/]{0,25}?(\d+(?:\.\d+)?)\s*[x\u00d7]\s*(\d+(?:\.\d+)?)\s*mm", t[m.end():m.end() + 60], re.I)
        # a leaded outline's width is the first size as written (TSSOP-8_4.4x3mm is 4.4 wide, SOIC-8_3.9x4.9mm 3.9)
        width = None if kind == "DIP" else (float(raw.group(1)) if raw and kind not in ("QFN", "DFN") else
                                            (body or (None,))[0] or a.get("body_w"))
        if kind == "TSSOP" and width and width <= 3.1 and (not body or max(body) <= 3.1):
            kind = "MSOP"                                 # KiCad's TSSOP-8_3x3mm / TSSOP-10_3x3mm: the MSOP body
        if kind == "SSOP" and width and width <= 4.0:     # a 3.9 mm SSOP is the QSOP body (DigiKey lists QSOPs so)
            kind = "QSOP"
        out.append((kind, pins, width, body))
    return out


# a family named without its pin count ('TSSOP', '16-pin SOIC'), in capitals ('so' is a word): the outline kinds it is written for
_BARE_FAMILY = re.compile(rf"(?<![A-Za-z0-9])({'|'.join(sorted(set(_FAMILY_KIND) - {'SO'}, key=len, reverse=True))})(?![A-Za-z]|[-_ ]?\d)")
_WRITTEN_FOR = [{"TSSOP", "MSOP"}, {"SSOP", "QSOP"}, {"QFN", "DFN"}]


def _bare_families(text):
    """The outline kinds the package families in a text can be when none has its pin count: 'TSSOP' is an MSOP too, 'SOP' any small outline."""
    if _families_named(text):
        return set()
    named = {f for f in _BARE_FAMILY.findall(re.sub(r"https?://\S+", " ", text))}
    out = {_FAMILY_KIND[f] for f in named}
    out |= {k for pair in _WRITTEN_FOR if pair & out for k in pair}
    return out | ({"SO", "SSOP", "QSOP", "TSSOP", "MSOP", "TSOP"} if "SOP" in named else set())


# names the trade and KiCad use for more than one land: each of them can be meant
_MAY_BE = [(re.compile(rf"(?i)(?<![A-Z0-9])(?:{name})(?![A-Z0-9]|[-_]\d)"), lands) for name, lands in (
    (r"SOT[-_ ]?223(?:[-_]?[34]L?)?|TO[-_ ]?261(?:[-_]?4|AA)?", ("SOT-223", "SOT-223-3_TabPin2")),
    (r"SOT[-_ ]?23[-_]?3L?", ("SOT-23", "SOT-23-3")), (r"SOT[-_ ]?26", ("SOT-23-6", "SC-74-6_1.55x2.9mm_P0.95mm")),
    (r"SC[-_ ]?70", ("SOT-323_SC-70", "SOT-353_SC-70-5", "SOT-363_SC-70-6")))]
_TAB_NAME = re.compile(r"(?i)(?<![A-Z0-9])(?:D-?PAK|TO[-_ ]?252|(DDPAK|D(?:2|\u00b2)-?PAK|TO[-_ ]?263))(?:[A-C][A-D]|[-_]?(\d)L?)?(?![A-Z0-9]|[-_]\d)")


def _tab_lands(text, family):
    """The TO-252 / TO-263 lands a text can mean. KiCad counts the leads (TO-252-2, or -3 with the cut middle lead drawn),
    a distributor the tab as well ('TO-252-3, DPak (2 Leads + Tab)'). family: a bare 'DPAK' gives no lead count."""
    from . import stdparts as SP
    out, leads = set(), re.search(r"(?i)\((\d)\s*(?:straight\s*)?leads?\s*\+\s*tab", text)
    named = [(m.group(1), int(leads.group(1)) + 1 if leads else int(m.group(2) or 0)) for m in _TAB_NAME.finditer(text)]
    for d2, n in [x for x in named if x[1]] or named:              # ('DDPAK/TO263-5': the name with the count says it)
        for land in SP.packages():
            k = re.match(r"TO-(252|263)-(\d)", land)
            if k and (k.group(1) == "263") == bool(d2) and (int(k.group(2)) in (n - 1, n) if n else family or k.group(2) in "23"):
                out.add(land)
    return out


def _lands_named(text, diode, weak=False, kind=None, may=False):
    """Every standard-table land a text names, read whole and by its comma / slash parts ('SOT-23-5 Thin, TSOT-23-5'
    names SOT-23-5 and TSOT-23-5). weak (a description): a bare family name ('SOT23' on a 5-pin regulator) names
    the 3-lead package only for a transistor or diode (stdparts.named_package). may (a check that holds, never one that
    confirms): every land the text can mean, both of 'SOT-223', a diode's 'TO-220' as the 3-lead one."""
    from . import stdparts as SP
    t = str(text or "")
    out = set()
    diode = diode or may and bool(re.search(r"(?i)(?<![A-Z0-9])(?:DO|SOD)-?\d\d", t))    # a diode's outline on any line
    for frag in [t] + [f for f in re.split(r"[,;/]|\s+-\s+", t) if f.strip()]:
        n, why = SP.named_package(frag, diode=diode, weak=weak, kind=kind)
        if not n and may and diode:
            n = SP.named_package(frag, weak=weak, kind=kind)[0]
        if n:
            out.add(n)
        elif "ambiguous (KiCad has" in str(why or ""):   # TO-252-2: either tab numbering, the same outline
            out.update(n for n in re.findall(r"(?:has|and) (\S+?)(?=[ ,)])", str(why).split("ambiguous", 1)[1])[:4]
                       if n in SP.packages())
    if may:
        out = {n for n in out if not n.startswith(("TO-252-", "TO-263-"))} | _tab_lands(t, weak and kind not in ("Q", "D", "LED"))
        for rx, lands in _MAY_BE:
            if rx.search(t) and not out & set(lands):             # ('SC-70, SOT-323': the other name says which)
                out.update(lands)
    return out


_DRAWN = ("gullwing", "qfp", "qfn", "dip", "bga")           # package types a read and a text's words both name
# outlines no table of lands here has: their lead form (None: flat or gull-wing leads, a read may call them either),
# lead count and body
_OTHER_OUTLINES = ((re.compile(r"(?i)(?<![A-Z0-9])T?SOT-?23-([4-9])(?!\d)"), "gullwing", int, [[1.6, 2.9]]),
                   (re.compile(r"(?i)(?<![A-Z0-9])(\d{1,4})-[A-Z]{0,3}BGA(?![A-Z])"), "bga", int, []),
                   (re.compile(r"(?i)(?<![A-Z0-9])SOT-?(553|563|665|666)(?!\d)"), None,
                    {"553": 5, "563": 6, "665": 5, "666": 6}.get, [[1.2, 1.6]]))


def read_package(spec):
    """What package a datasheet read identified, kept in the record of a land built from it (put_datasheet), so that the
    checks can compare that land with the BOM line and the part search too: {"name", "type", "pins", "pitch", "body":
    [width, length], "pad": an exposed pad or tab, which a pin count may count or not}. name is spelled like a land's:
    the checked package the read's numbers are (SOT-23-5, TSSOP-16_4.4x5mm_P0.65mm), a chip's size (0603_1608Metric),
    else the outline its lead form names with its pin count and body (QFN-16_3x3mm); '' when none of them names it."""
    from . import stdparts as SP
    num = lambda k: (CC._val(spec.get(k)) or (None,))[0]
    t, n = spec.get("package_type"), spec.get("pin_count") if isinstance(spec.get("pin_count"), int) else None
    body = [num("body_width"), num("body_length")]
    body = body if all(body) else None
    size = f"_{body[0]:g}x{body[1]:g}mm" if body else ""
    try:
        name = SP.identify(spec)[0] or ""
    except Exception:                                 # noqa: BLE001 -- a read the table cannot judge has no table name
        name = ""
    if not name and t == "chip" and n in (None, 2) and body:
        chip = SP._chip_dims(f"{body[1]:g}x{body[0]:g}mm")
        name = f"{chip}_{SP.IMP2MET[chip]}Metric" if chip in SP.IMP2MET else ""
    if not name and n and t in ("qfn", "qfp", "dip"):
        name = f"{t.upper()}-{n}{size}"
    return {"name": name, "type": t, "pins": n, "pitch": num("pitch"), "body": body,
            "pad": bool(spec.get("exposed_pad") or spec.get("tab")), "bare": _no_thermal_pad(spec)}


def _no_thermal_pad(spec):
    """A surface-mount land read with no thermal pad and no tab: none of its own, and none in its pad table, by its role or
    its size (a power transistor's drain pad, over twice another pad, is numbered as a drain lead)."""
    from . import footprint_adv as FA
    if spec.get("exposed_pad") or spec.get("tab") or spec.get("package_type") in ("bga", "pin_header", "connector"):
        return False
    if not spec.get("pad_table"):
        return True
    try:
        pads = FA._expand_table(spec["pad_table"])
        area = [float(p.get("w") or 0) * float(p.get("h") or 0) for p in pads]
    except Exception:                                 # noqa: BLE001 -- a table too odd to expand: not known
        return False
    return bool(pads) and not any(p.get("drill") or FA._role(p) == "thermal" for p in pads) and max(area) <= 2 * min(area)


def _thermal_pad_missing(st, ln, row):
    """package_clash for a land with no thermal pad and no tab, built from the datasheet read or taken from the standard table,
    while the package name the read gave, the BOM's footprint or the part search's listing names one (audit 2026-12-22,
    REL-10, DS2: both reads of a MP2307DN left it out, and the note that said so held nothing). KiCad's own land of a
    part is not asked (its SHT40 has no pad on purpose), nor a listing that leaves the words out: shops do so often."""
    from . import stdparts as SP
    fp = st.get("footprint")
    built, read = _named_land(fp), {} if _land_source(fp) else (fp or {}).get("read") or {}
    if not (read.get("bare") if read else built in SP.packages() and _no_thermal_pad(SP.spec(built))):
        return None
    listed = [] if row.get("src_several") else [_listed_case(row), row.get("src_package_device")]
    for w, t in [("read's own package name", st.get("read_name")), ("BOM footprint", ln.get("footprint")),
                 *(("part search package", t) for t in listed),
                 *(("BOM description", t) for t in [ln.get("description")] if PAD_SAID.search(str(t or "")))]:
        said = NO_PAD.sub(" ", str(t or ""))
        if SP.EP_WORD.search(said) or H_FORM.search(said) or SP.CASE_LEADS_TAB.search(said):
            built = built or f"{read.get('pins') or 'some'}-pin {read.get('type') or 'package'}"
            return (f"footprint: the land built is {built}{' (from the datasheet read)' if read else ''} but the {w} names "
                    f"a thermal pad or tab, which that land has not ({str(t).strip()[:60]!r}): check which package the part has")
    return None


def _packages_said(text, diode, kind):
    """What packages a text names, by their numbers: [(as said, {"type", "pins", "pitch", "bodies": [[short, long]],
    "width"})]. A family with a pin count (16-TSSOP) stands for every KiCad outline of that name and count, or for the
    body width the text gives; a table land (SOT-23-5, SMA) for its own numbers; a chip size for its body. A bare
    family name (SOT23, MSOP) gives no pin count: not understood."""
    from . import stdparts as SP
    num = lambda s, k: (CC._val(s.get(k)) or (None,))[0]
    text = re.sub(r"(?i)(?<=\d-)([VX])F(DFN|QFN)(?![A-Z])", r"\1\2", str(text or ""))    # DigiKey's 10-VFDFN, 20-XFQFN
    out = []
    for rx, t, leads, bodies in _OTHER_OUTLINES:
        out += [(m.group(0), {"type": t, "pins": leads(m.group(1)), "bodies": bodies}) for m in rx.finditer(text)]
    for n in sorted(_lands_named(text, diode, weak=True, kind=kind, may=True)):
        s = SP.spec(n)
        b = sorted(v for v in (num(s, "body_length"), num(s, "body_width")) if v)
        o = (s.get("pad_table") or {}).get("body") if len(b) != 2 else None
        if o:                                             # a diode, tab or through-hole land: the body its outline draws
            b = sorted((o["x2"] - o["x1"], o["y2"] - o["y1"]))
        out.append((n if n.startswith("D_") else n.split("_")[0], {"type": s.get("package_type"), "pins": s.get("pin_count"), "pitch": num(s, "pitch"),
                        "bodies": [b] if len(b) == 2 else [], "drawn": bool(o)}))
    for k, n, width, body in _families_named(text):
        t = {"QFN": "qfn", "DFN": "qfn", "QFP": "qfp", "DIP": "dip"}.get(k, "gullwing")
        said = {"type": t, "pins": n, "family": k, "bodies": [], "width": width if t in ("gullwing", "qfp") else None}
        if t == "qfn" and body:
            said["bodies"] = [sorted(body)]
        elif t == "gullwing" and not width:               # TSSOP-8: 4.4 mm, or NXP's 3 mm; SSOP-16: 3.9, 4.4 or 5.3
            places = re.search(rf"(?i)[A-Z][-_ ]?{n}-(\d{{1,2}})(?![\d.]|\s?(?:mm|mil|x))", text)      # SOIC-14-16: 14 leads in the
            places = int(places[1]) if places and n < int(places[1]) <= 2 * n else n                    # 16 places of its body
            said["places"] = places
            said["bodies"] = [sorted(g["body"]) for g, _ in SP._generic() if g["pins"] == places and
                              (_FAMILY_KIND.get(g["fam"]) == k or {_FAMILY_KIND.get(g["fam"]), k} in
                               ({"TSSOP", "MSOP"}, {"SSOP", "QSOP"}))]
            if out and not said["bodies"]:                # '5-TSSOP, SC-70-5, SOT-353': no outline of its own, the other
                continue                                  # name says which
        out.append((f"{_an(str(n))} {n}-pin {k} outline" + (f" {width:g} mm wide" if said["width"] else "") +
                    (f" {body[0]:g}x{body[1]:g} mm" if t == "qfn" and body else ""), said))
    return out


def _read_fits(read, said):
    """The package a text names (_packages_said) can be the one a datasheet read identified (read_package). Only what
    both sides give is compared: the lead form, the pin count (one either way where an exposed pad or a tab may be
    counted), the coarse or fine pitch of a leaded family, the body."""
    n, m = read.get("pins"), said.get("pins")
    drawn = read.get("type") in _DRAWN and said.get("type") in _DRAWN
    if n and m and abs(n - m) > (1 if read.get("pad") or not drawn and 2 not in (n, m) else 0):
        return False
    if drawn and read["type"] != said["type"]:
        return False
    pitch, body, fam = read.get("pitch"), read.get("body"), said.get("family")
    if pitch and read.get("type") == "gullwing" and fam and (n or 0) > 6 and (fam == "SO") != (pitch >= 1.0):
        return False                                  # an SO has 1.27 mm between its leads, the shrink outlines under 1
    # a three-lead package has two leads on one side, two pitches apart: its 'e' (0.95) or its 'e1' (1.9) is read
    fits = [pitch] + ([2 * pitch, pitch / 2] if n == 3 else []) if pitch else []
    if fits and said.get("pitch") and drawn and all(abs(x - said["pitch"]) > 0.1 for x in fits):
        return False
    if body and said.get("width"):                    # (a read that turned the body gives its width as the length)
        return abs(body[0] - said["width"]) <= 0.35 or abs(body[1] - said["width"]) <= 0.15
    if body and said.get("bodies"):
        near = 0.25 if fam in ("QFN", "DFN") else 0.45
        sides = sorted(body)[:1 if (n == 2 or m == 2) else 2]     # (two leads: the overall length is read as the body's)
        part = 0.12 if said.get("drawn") else 0                   # (a drawn D2PAK is 10.25 mm long, a read gives 9.15)
        return any(all(abs(x - y) <= max(near, part * y) for x, y in zip(sides, b)) for b in said["bodies"])
    return True


def _tant_cases(text):
    """The tantalum EIA sizes a text names: '3528-21', 'CP_EIA-3528-21_Kemet-B', 'case B', '1411 (3528 Metric)',
    a bare imperial case '1411' -> {'3528'} (the metric size; the height is not compared)."""
    from . import stdparts as SP, mpn_decode as MD
    t = str(text or "")
    got = {m.group(1) for m in SP.EIA_CASE.finditer(t)}
    got |= {MD.TANT_CASE[m.group(1).upper()].split("-")[0] for m in SP.CASE_LETTER.finditer(t)
            if m.group(1).upper() in MD.TANT_CASE}
    got |= {m.group(1) for m in re.finditer(r"(?<!\d)(3216|3528|6032|7343)\s*Metric", t, re.I)}
    got |= {_TANT_IMPERIAL[m.group(1)] for m in re.finditer(r"(?<![\d.])(1206|1411|2312|2917)(?![\d.])", t)}
    return got


# crystal and oscillator size codes (length x width in 0.1 mm): 3225 is 3.2 x 2.5 mm
_XTAL_CODE = {"1210": (1.2, 1.0), "1612": (1.6, 1.2), "2012": (2.0, 1.2), "2016": (2.0, 1.6), "2520": (2.5, 2.0),
              "3215": (3.2, 1.5), "3225": (3.2, 2.5), "5032": (5.0, 3.2), "6035": (6.0, 3.5), "7050": (7.0, 5.0)}


def _crystal_clash(built, texts):
    """A crystal land's body ('_3.2x2.5mm') and pad count ('-4Pin') against a body ('2.0x1.6mm'), a size code ('2520')
    or a pad count ('4-SMD') a text names."""
    m = re.search(r"_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", built)
    body = tuple(sorted((float(m.group(1)), float(m.group(2))), reverse=True)) if m else None
    pins = re.search(r"-(\d+)Pin", built)
    for w, t in texts:
        said = [tuple(sorted((float(a), float(b)), reverse=True)) for a, b in
                re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)(?:\s*mm)?(?![\d.])", t)]
        said += [_XTAL_CODE[c] for c in re.findall(r"(?<![\d.])(\d{4})(?![\d.])", t) if c in _XTAL_CODE]
        if body and said and not any(all(abs(x - y) <= 0.15 for x, y in zip(body, b)) for b in said):
            return (f"footprint: the land built is {built} ({body[0]:g}x{body[1]:g} mm) but the {w} names "
                    f"{said[0][0]:g}x{said[0][1]:g} mm ({t[:60]!r}): check which size the crystal is")
        n = re.search(r"(?<!\d)(\d)-SMD\b", t)
        if pins and n and n.group(1) != pins.group(1):
            return (f"footprint: the land built is {built} ({pins.group(1)} pads) but the {w} names {n.group(1)} "
                    f"pads ({t[:60]!r}): check which package the crystal has")
    return None


def _positions_clash(built, texts):
    """A connector land's positions (rows x cols in its name: _1x04, _2x05; mounting pads apart) against a count a
    text names ('3POS', '5 positions', '10-pin') or the symbol's name draws (Conn_01x04)."""
    m = re.search(r"_(\d+)x(\d+)(?:-\d+MP)?_", built)
    if not m:
        return None
    have = int(m.group(1)) * int(m.group(2))
    for w, t in texts:
        said = {int(x) for x in re.findall(r"(?i)(?<![\d.])(\d{1,3})\s*[- ]?\s*(?:POS(?:ITIONS?)?|WAYS?|CONTACTS?|PINS?)\b", t)}
        said |= {int(a) * int(b) for a, b in re.findall(r"^Conn_(\d\d)x(\d\d)(?!\d)", t)}
        if said and have not in said:
            return (f"footprint: the land built is {built} ({have} positions) but the {w} names {min(said)} "
                    f"({t[:60]!r}): check which connector the part is")
    return None


def _code_names_land(mpn, code, land):
    """Two more conditions on an IC maker's ordering code (mpn_decode.ic_package -> (text, code)) naming a land
    (other_makers_land): the code read is the longest code of the maker's table that the part number's letters hold
    (a code followed by a packing letter is not a shorter code: TI's NT is the narrow DIP, PT the LQFP, never N or P
    on a reel); and a DIP code names a DIP land only by its row spacing, the land's own (_W): '8-DIP (0.300",
    7.62mm)' names DIP-8_W7.62mm, a count-only '24-DIP' (made 0.300" and 0.600" wide) names no DIP land."""
    from . import mpn_decode as MD
    text, c = code
    s = re.sub(r"(?:G4|Q1)$", "", re.sub(r"\s+", "", str(mpn or "")).upper())
    after = re.search(re.escape(str(c)) + r"([RT])$", s)
    if after and str(c) + after.group(1) in MD.TI_CODES:
        return False
    if re.search(r"(?i)\bDIP\b|\d-DIP", f"{text} {land}"):
        said = re.search(r"(\d+(?:\.\d+)?)\s*mm\)", str(text))
        drawn = re.search(r"_W(\d+(?:\.\d+)?)mm", str(land))
        return bool(said and drawn) and abs(float(said.group(1)) - float(drawn.group(1))) < 0.01
    return True


def _built_pins(built):
    """The lead count a KiCad / table land's name says: SOIC-8_3.9x4.9mm_P1.27mm 8, SOT-23-5 5, SOT-353_SC-70-5 5,
    SOT-23 3 (KiCad's 3-lead name), TSSOP-16_4.4x5mm_P0.65mm 16; None for a name with no count."""
    b = str(built or "")
    m = re.match(r"(?i)(?:[A-Z]*SOIC|SO|[A-Z]*SSOP|[A-Z]*SOP|[A-Z]*TSOT-23|SOT-23|SC-70|SC-74|[A-Z]*DIP|[A-Z]*QFP)-(\d{1,3})"
                 r"(?![\d.])", b)
    if m:
        return int(m.group(1))
    return {"SOT-23": 3, "SOT-323_SC-70": 3, "SOT-353_SC-70-5": 5, "SOT-363_SC-70-6": 6}.get(b)


def _package_words(item, ln, row, pins):
    """[(which cell, its text)]: every text of the line, the part search and the part number's own codes that can name the
    part's package. pins: the land's, for a maker's ordering code (it names the outline, the count comes with the land)."""
    from . import stdparts as SP, mpn_decode as MD
    from .bom_triage import package_cells
    texts = [("BOM footprint", ln.get("footprint")), ("BOM description", ln.get("description")),
             ("BOM value", ln.get("value")), ("part search package", _listed_case(row)), ("part search package", _listed_size(row)),
             (_lcsc_words(ln), row.get("src_lcsc")), ("part search description", row.get("src_description"))]
    texts += [(f"BOM column {h!r}", c) for h, c in package_cells(ln)]
    texts = [(w, str(t).strip()[:4000]) for w, t in texts if str(t or "").strip()]   # (as long as a BOM description may be)
    mpn = _par(item).get("Manufacturer Part Number", "")
    # the maker's ordering code names a package too (MD.ic_package), for a no-lead land as well: a QFN built for TI's
    # suffix PW, a TSSOP (audit 2026-12-21, REL-2)
    for maker in dict.fromkeys(str(m or "").strip() for m in (ln.get("manufacturer"), row.get("src_manufacturer"),
                                                              _par(item).get("Manufacturer"))):
        code = MD.ic_package(mpn, maker, pins) if maker and pins else None
        if code:
            texts.append((f"part number's {maker} package code {code[1]!r}", code[0]))
            break
    series = SP.series_package(mpn)                           # SMBJ5.0A: the series name carries the package (B2)
    if series:
        pre = re.match(r"(?i)(?:P\d|1\.5|1)?SM[ABC]J?", mpn.strip())
        texts.append((f"part number's series name ({pre.group(0).upper() if pre else series}: {series})", series))
    return texts


def package_clash(st, item, ln, row, kind):
    """What the line's own texts say against the land built: another outline (_outline_clash), else a thermal pad it has not."""
    return _outline_clash(st, item, ln, row, kind) or _thermal_pad_missing(st, ln, row)


def _cell_against_chip(fp, item, ln, chip, built):
    """What the line's Footprint cell says against the two-pad chip that was built when the cell does not name that chip's size as a whole, so the size came
    from the part number, the Value or the Description (2026-12-24: 'RF-C0402' beside the number of an 0201, 'MELF' beside '10k 0805' went out as if
    the cell were empty). Beside a part number only another size or another body speaks against the chip; what is not understood ('Observed_R6') says
    nothing. A line without one has only its words, so there every word of the cell must be understood of a plain chip of that size. Not asked of a footprint
    a person picked for this very line."""
    from . import stdparts as SP
    cell, kind = str(ln.get("footprint") or "").strip(), next((k for k, pre in SP.CHIP_PREFIX.items() if built.startswith(pre + "_")), None)
    if fp.get("chosen") and (not fp.get("chosen_for") or _settled_by_pick(fp, item, ln)):
        return None                                                            # (who picked this footprint has read the cell)
    if not cell or not kind or built.casefold() in (SP._strip_lib(cell).strip().casefold(), str(SP.kicad_name_now(cell, kind, SP.kicad_names())).casefold()):
        return None                                                            # (the land has the cell's name, or the one KiCad gave it later)
    said = SP.chip_size(cell, strict=True, kind=kind)
    sizes = {said} if said in SP.IMPERIAL else SP.cell_sizes(cell, kind)
    if sizes and chip not in sizes:
        return f"footprint: the land built is {chip} ({built}) but the BOM footprint says {'/'.join(sorted(sizes))} ({cell[:60]!r}): check which size the part is"
    if said == chip:
        return None
    if kind in ("R", "C", "L", "F") and (SP.other_body(cell) or kind == "C" and SP.says_polarized(cell) or _lands_named(cell[:200], True, kind="D", may=True) or
                                         (_tant_cases(cell) or {_TANT_IMPERIAL.get(chip)}) != {_TANT_IMPERIAL.get(chip)}) or \
            kind in ("R", "C") and not (_mpn_of(item) or any(SP.embedded_parts(ln.get(k), kind)[0] for k in ("value", "description"))) \
            and SP.cell_left(cell, chip, kind):
        return f"footprint: the land built is {built} but the BOM footprint says {cell[:60]!r}: check which package the part has"
    return None


def _outline_clash(st, item, ln, row, kind):
    """'footprint: ...' when the land built is a standard outline (a KiCad or table land: SOT-23-5, SOIC-8, D_SMA, a
    tantalum case, a chip size) and one of the line's own texts -- the BOM's footprint, description or value, the part
    search's package or description -- names another one. Which source was read first must not decide a package two
    sources disagree on (a part search's SC-70-5 on a DBV SOT-23-5 part, an SMB package with an SMA description, a
    case-A footprint on a case-B tantalum code), so a person says which. A text naming no outline, or the land built
    among those it names, is no clash."""
    from . import stdparts as SP, mpn_decode as MD
    fp = st.get("footprint")
    built, lib, own = _named_land(fp), _named_lib(fp), _own_named(fp)
    read = {} if _land_source(fp) else (fp or {}).get("read") or {}      # a land built from the datasheet read
    if not built and not read:
        return None
    mpn = _par(item).get("Manufacturer Part Number", "")
    pins = read.get("pins") or _built_pins(built) or next((f[1] for f in _families_named(built)), None)
    texts = _package_words(item, ln, row, pins)
    special = next((o for n in (mpn, row.get("src_mpn")) if (o := _search_refuses({"src_mpn": n}, built))), "")    # (no listing: too)
    if built in SP.TANT_LAND.values():                        # a tantalum case: size by code, words and part number
        have = built.split("-")[1]
        said = [(w, t, c) for w, t in texts for c in _tant_cases(t)]
        d = MD.decode(mpn)
        if d and d["kind"] == "CP" and d.get("case"):
            said.append(("part number", mpn, d["case"].split("-")[0]))
        other = [(w, t, c) for w, t, c in said if c != have]
        if other:
            w, t, c = other[0]
            return (f"footprint: the land built is the {have} tantalum case ({built}) but the {w} names {c} "
                    f"({t[:60]!r}): check which case the part is")
        return None
    # a crystal's body and pad count by its land's name, a connector's position count by its land's rows x cols (a KiCad
    # land kept in the person's own library is known by its name: that library has its own name)
    if lib in ("Crystal", "Oscillator") or own and built.startswith(("Crystal_", "Oscillator_")):
        from .bom_triage import other_cells              # (package_cells gives a metric chip code as its inch code: 3225 -> 1210)
        wrote = {f"BOM column {h!r}": c for h, c in other_cells(ln).items()}
        return _crystal_clash(built, [(w, wrote.get(w, t)) for w, t in texts])
    if lib.startswith("Connector") or own and "TerminalBlock" not in built and \
            re.search(r"_\dx\d\d(?:-\d+MP)?_P\d", built):
        return _positions_clash(built, [*texts, *(("schematic symbol", n) for n in _drawn_names(ln))])
    order = st.get("ordering") or {}           # what the PDF's own ordering table says about exactly this part number
    if order.get("package"):
        texts.append((f"datasheet's ordering table (page {order.get('page')})", order["package"]))
    chip = SP.chip_size(built, strict=True) if built else None
    if chip and not str(chip).startswith("conflict"):        # a chip land: the part search's size words too
        if not read and not SP.MAKER_LAND.match(built) and (other := _search_refuses(row, built) or special) and _two_pads(fp):
            return f"footprint: the land built is {built} but the {other}: check which package the part has"
        for w, t in texts:
            if not w.startswith("part search") and not (read and w == "BOM footprint"):
                continue                                      # (the BOM's own texts: chip_size_clash)
            said = SP.chip_size(t)
            if said and str(said).startswith("conflict"):
                continue
            tant = set() if said else _tant_cases(t)          # a case-B tantalum's listing on a 1206 chip land
            if len(tant) == 1 and _TANT_IMPERIAL.get(chip) not in tant:
                said = f"tantalum case {min(tant)}"
            if said and said != chip:
                return (f"footprint: the land built is {chip} ({built}) but the {w} says {said} ({t[:60]!r}): "
                        "check which size the part is")
        for w, cell in texts:                                 # 'SOT-89' on an RC0603FR-0710KL (second reader, 2026-12-22)
            if (w == "BOM footprint" or w.startswith("BOM column")) and not SP.chip_size(cell) and (_families_named(cell[:200]) or _lands_named(
                    cell[:200], kind in ("D", "LED") or built.startswith("D_"), kind=kind) or _sits_another_way(cell[:200], built)):
                return f"footprint: the land built is {built} but the {w} says {cell[:60]!r}: check which package the part has"
        return _cell_against_chip(fp, item, ln, chip, built)
    if built and not read and kind in ("R", "C", "L") and (lib.endswith("_THT") or SP.other_body(built) or built.startswith(("D_", "CP_Elec_"))):
        for w, t in texts:                                       # '10k 0805' on the land of a part with wires, a MELF, a diode, a can
            if w != "BOM footprint" and (w != "BOM value" or SP.value_names_size(t, kind)) and SP.chip_size(t, kind=kind) in SP.IMPERIAL:
                return f"footprint: the land built is {built} but the {w} says {t[:60]!r}: check which package the part has"
    # passive_kind names no diode and no transistor: a diode is known by its land (KiCad's name, one's own 'SMA') or folder
    cat = str(item.get("folder") or "").rsplit("/", 1)[-1]
    diode = kind in ("D", "LED") or built.startswith("D_") or cat == "Diodes" or \
        own and not _lands_named(built, False) and bool(_lands_named(built, True))
    mine = _families_named(built)
    # a table land: compared by name too (another maker's land: by family); a person's own library spells it their way
    # (SOT23-5, SC70-5, DO-214AC), and what the name can mean counts ('SOT-23-3': KiCad's land of it, or a SOT-23)
    lands = own and _lands_named(built, diode, kind="D" if diode else kind, may=True) or {built} & set(SP.packages())
    if own and (fp.get("pads") or 3) > 3:
        lands -= {"SOT-23"}                                       # (one's 'SOT23' of five pads: the family, not the 3-lead land)
    # a description's bare 'SOT23' is a diode's or transistor's 3-lead package, but the family beside a land of more leads
    if (diode or cat == "Transistors" or read.get("pins")) and (read.get("pins") or 0) - bool(read.get("pad")) <= 3 and \
            not any(re.match(r"(?:T?SOT-23|SC-74)-[4-9]", n) for n in lands):
        kind = "D" if diode else "Q"
    if read:
        return _read_clash(read, texts, order, diode, kind)
    # (its case text is not asked: a 'TO-220-2 Full Pack' has the pads of the plain one)
    said = {k: row.get(k) for k in ("src_description", "src_dims")}
    other = next((o for n in sorted(lands) if (o := _search_refuses(said, n))), special)
    if other and _two_pads(fp):
        return f"footprint: the land built is {built} but the {other}: check which package the part has"
    for w, t in texts:
        if w == "BOM value" and not re.search(r"[A-Za-z]{2}", t):
            continue
        bare = w.startswith("BOM column") and re.fullmatch(r"(?i)\s*SOT-?23\s*", t)      # 'SOT-23' under Package: often the family too
        named = _lands_named(t, diode, weak="description" in w or w == "BOM value" or bool(bare), kind=kind, may=True) if lands else set()
        if named and not named & lands and not any(SP._same_land([b, n]) or _same_outline(b, n) for b in lands for n in named):
            names = "/".join(sorted({n if n.startswith("D_") else n.split("_")[0] for n in named}))   # (SOT-363, no _SC-70-6)
            return (f"footprint: the land built is {built} but the {w} names {names} "
                    f"({t[:60]!r}): check which package the part has")
        if mine:
            kind_, pins, width, body = mine[0]
            no_lead = kind_ in ("QFN", "DFN")
            other = []
            for k2, p2, w2, b2 in _families_named(t):
                if {k2, kind_} in ({"TSSOP", "MSOP"}, {"SSOP", "QSOP"}) and not (width and w2):
                    continue          # NXP's 'TSSOP8' is a 3 mm body, a widthless SSOP may be a QSOP: names neither
                if k2 != kind_ or p2 != pins or (not no_lead and width and w2 and abs(width - w2) > 0.2) or \
                        (no_lead and body and b2 and any(abs(x - y) > 0.2 for x, y in zip(body, b2))):
                    other.append((k2, p2, w2, b2))
                else:
                    other = None                  # the land built is among the outlines it names ('8-SOIC / 8-TSSOP')
                    break
            if other:
                k2, p2, w2, b2 = other[0]
                size = f" {b2[0]:g}x{b2[1]:g} mm" if no_lead and b2 else f" {w2:g} mm wide" if w2 else ""
                return (f"footprint: the land built is {built} but the {w} names {_an(str(p2))} {p2}-pin {k2} "
                        f"outline{size} ({t[:60]!r}): check which package the part has")
            if (bare := _bare_families(t)) and kind_ not in bare:
                k2 = _BARE_FAMILY.search(t)[1]
                return (f"footprint: the land built is {built} but the {w} names {_an(k2)} {k2} outline ({t[:60]!r}): check which package the "
                        "part has")
        elif lands and not named:
            # a SOT's or a TO's land and an outline of another kind (one listing: 'TSOT23-8', case '10-VFDFN Exposed Pad')
            said = _packages_said(t, diode, kind)
            if said and not any(_read_fits(read_package(SP.spec(n)), s) for n in lands for _, s in said):
                return (f"footprint: the land built is {built} but the {w} names {said[0][0]} "
                        f"({t[:60]!r}): check which package the part has")
    return None


def _lands_meant(text, diode, kind, weak, chip):
    """The standard table's lands a text can mean, as names, and KiCad's outlines of that name the table has no land of, as
    (pitch, pins, with legs, body): an own land that can be one (easyeda_check.may_be) may be right ('SSOP-16' is 3.9, 4.4 or
    5.3 mm wide). chip: read a chip's size ('0603' is one, whatever the part is) and, for a polarized capacitor, a tantalum's case."""
    from . import stdparts as SP
    size = SP.chip_size(text) if chip else None
    if chip and kind == "CP":
        return {n for n in SP.TANT_LAND.values() if n.split("-")[1] in _tant_cases(text)}, set()
    if size and not str(size).startswith("conflict"):
        return {n for n in SP.packages() if re.match(rf"(?:R|C|L|LED|D|Fuse)_{size}_\d+Metric$", n)}, set()
    if text in SP.kicad_names() and text not in SP.packages():       # KiCad's name of one land the table has not: the
        return {plain_land(text)} & set(SP.packages()), set()        # plain one's, for a hand-solder copy
    names = _lands_named(text, diode, weak=weak, kind=kind, may=True)
    if names or SP.POWER_PKG.search(text) or (SP._free_attrs(text) or {}).get("variant"):
        return names, set()                           # (a power package, pins left out: not the outline the name begins with)
    other, pad = set(), SP.EP_WORD.search(text)
    for k, pins, width, body in _families_named(text):
        like = {"TSSOP", "MSOP"} if k in ("TSSOP", "MSOP") else {"SSOP", "QSOP"} if k in ("SSOP", "QSOP") else {k}
        if k in ("QFN", "DFN") and not body:
            continue                                  # (a no-lead package without its body size names no outline)
        for n in SP.kicad_names() if k == "DIP" else ():
            if re.match(rf"DIP-{pins}_W[\d.]+mm$", n):
                names, other = (names | {n}, other) if n in SP.packages() else (names, other | {(2.54,)})
        for g, n in SP._generic():
            if _FAMILY_KIND.get(g["fam"]) not in ({k} if width else like) or g["pins"] != pins or pad and not g["ep"] or \
                    width and k not in ("QFN", "DFN") and not any(abs(width - b) <= 0.2 for b in g["body"]) or \
                    body and k in ("QFN", "DFN") and any(abs(x - y) > 0.2 for x, y in zip(g["body"], body)):
                continue
            if n in SP.packages():
                names = names | {n}
            elif k in ("QFN", "DFN") or not any(          # (another exposed pad under leads the table has: not one it lacks)
                    m in SP.packages() and _FAMILY_KIND.get(t["fam"]) == _FAMILY_KIND.get(g["fam"]) and
                    (t["pins"], t["pitch"]) == (g["pins"], g["pitch"]) and abs(t["body"][0] - g["body"][0]) <= 0.2 and
                    (g["ep"] or not t["ep"]) for t, m in SP._generic()):
                other = other | {(g["pitch"], pins, k not in ("QFN", "DFN"), g["body"])}
    return names, other


def own_land_clash(st, item, ln, row, kind, text):
    """(hold, note) for a footprint from the person's own library, by its pads (text: the .kicad_mod). package_clash reads
    a land by its name, which in a library of one's own says what its owner likes: MYRES with the pads of an 0402 on an
    0603 line, or such a land called R_0603_1608Metric, was released without a word (audit 2026-12-21, SEC-21). So
    the pads are set beside the standard land of each package the line, the part search, the part number or the
    footprint's name gives (easyeda_check.own_land_fits: a house's longer or shorter pads fit). Placed otherwise:
    held, naming both. Nothing names a standard package: a note says that the land was compared with nothing."""
    from . import easyeda_check as EK, mpn_decode as MD, stdparts as SP
    fp = st.get("footprint") or {}
    src = str(fp.get("source") or "")
    own = EK._pads(text) if src.startswith("local:") else []
    if not own:
        return None, None
    built, mpn = src.split(":")[-1], str(_par(item).get("Manufacturer Part Number") or "")
    cat = str(item.get("folder") or "").rsplit("/", 1)[-1]
    diode = kind in ("D", "LED") or cat == "Diodes"
    kind = "D" if diode else kind or ("Q" if cat == "Transistors" else None)
    leads = {p[0] for p in own}
    words = [(w, SP._strip_lib(t).strip() if w == "BOM footprint" else t, t) for w, t in _package_words(item, ln, row, len(leads))]
    makers = [m for m in (ln.get("manufacturer"), row.get("src_manufacturer"), _par(item).get("Manufacturer")) if str(m or "").strip()]
    sizes = {SP.mpn_size(mpn, m)[1] for m in makers or [""]} | ({SP.sensor_size(mpn)} if kind in SENSOR_KINDS else set())
    code = MD.decode(mpn) or {}
    words += [("part number", s, mpn) for s in sorted(x for x in sizes | {code.get("case") if kind == "CP" else None} if x)]
    if not any(_name_key(t) == _name_key(built) for w, t, _ in words if w == "BOM footprint"):
        words.append(("footprint's own name", built, built))
    # a chip's size is its land's only for a plain part of two pads (an RGB LED, a side-looking one, an array: its body's)
    chip = len(own) == 2 and not SP.not_plain_chip([t for _, t, _ in words]) and not _search_refuses(row, built)
    numbered = not str((st.get("symbol") or {}).get("source") or "").startswith("local:")    # (one's own symbol: its pin
    compared, named = False, None                                         # numbers are the land's, whatever others use)
    for w, t, quote in words:
        if w == "BOM value" and not re.search(r"[A-Za-z]{2}|\d{4}.*[A-Za-z]", t):
            continue
        names, other = _lands_meant(t, diode, kind, "description" in w or w == "BOM value", chip)
        fits = EK.own_land_fits(text, names, numbered) if names else None
        if fits is None or not fits and any(EK.may_be(own, *o) for o in other):
            named = named or ((w, quote) if names or other or SP.chip_size(t) else None)
            continue
        compared = True
        if not fits:
            std = min(names, key=lambda n: (not n.startswith(f"{kind}_"), len(n), n))
            said = SP.chip_size(std) or "conflict"
            said = std if said.startswith("conflict") else said                     # (a tantalum case's name holds two codes)
            return (f"footprint: the land built is {built} (your own: {EK.pads_said(own)}) but the {w} names {said} "
                    f"({quote[:60]!r}; the standard land {std} has {EK.pads_said(EK._standard(std))}): check which package the "
                    "part has, and that footprint"), None
    if compared or len(leads) < 2:                            # (a test point, a hole: no package)
        return None, None
    if named:
        return None, (f"footprint: your own footprint {built} was not compared with a standard package: the {named[0]} names one "
                      f"({named[1][:60]!r}), but ecadlib has no land of it that yours ({EK.pads_said(own)}) can be compared with")
    return None, (f"footprint: your own footprint {built} was not compared with a standard package: neither the BOM line, the "
                  "part search nor the part number names one that ecadlib has a land for")


def own_direction_note(st, item, text, pins):
    """A note for a two-pin polarized part whose symbol and footprint both come from the person's own library when the
    footprint marks no end: which way round it is was compared with nothing (audit 2026-12-21, U1). A footprint that marks
    the other end than the symbol holds the part (footprint_rules)."""
    from . import footprint_rules as FR
    fp = st.get("footprint")
    if not (_own_named(fp) and str((st.get("symbol") or {}).get("source") or "").startswith("local:")) or \
            not FR.direction_unread(text, pins, _named_land(fp), FR.polar_device(item.get("description"), item.get("folder"))):
        return None
    says = " and ".join(f"pin {n} {str(v).strip() or '(no name)'}" for n, v in sorted(pins.items()))
    return (f"footprint: the direction was not checked: your own symbol calls {says}, and your own footprint {_named_land(fp)} "
            "shows no mark of either end that ecadlib can read")


def _read_clash(read, texts, order, diode, kind):
    """package_clash for a land built from a datasheet read (audit 2026-12-21, REL-2: such a land was compared with
    nothing, so a read of the QFN's page released a part whose number, BOM line, part search and ordering table all
    said TSSOP). The read's own numbers are compared, not its words: a package has many names and one outline. A text
    holds the part only when every package it names is understood and none can be the one read."""
    built = read.get("name") or f"{read.get('pins') or 'some'}-pin {read.get('type') or 'package'}"
    every = [(w, t, _packages_said(t, diode, kind)) for w, t in texts if w != "BOM value" or re.search(r"[A-Za-z]{2}", t)]
    # one cell says SOIC-14-16, another SOIC-16: the 16 places of that same body, not 16 leads (UCC256301)
    leads = {(s["family"], s["places"]): s["pins"] for *_, said in every for _, s in said if s.get("places", s["pins"]) != s["pins"]}
    for w, t, said in every:
        if said and not any(_read_fits(read, x) for _, s in said for x in (s, dict(s, pins=leads.get((s.get("family"), s["pins"]), s["pins"])))):
            return (f"footprint: the land built is {built} (from the datasheet read) but the {w} names {said[0][0]} "
                    f"({t[:60]!r}): check which package the part has")
    n, m = read.get("pins"), order.get("pins")
    if n and m and abs(n - m) > (1 if read.get("pad") or read.get("type") not in _DRAWN else 0):
        return (f"footprint: the land built is {built} (from the datasheet read) but the datasheet's ordering table (page "
                f"{order.get('page')}) names {m} pins ({order.get('part')!r}): check which package the part has")
    return None


_NUM = r"\d+(?:[.,]\d+)?"
_TEXT_DIMS = re.compile(rf"(?<![\d.])(?<!\d,)({_NUM})\s*[x×X*]\s*({_NUM})(?:\s*[x×X*]\s*({_NUM}))?\s*mm\b")
_NOT_BODY = re.compile(r"(?i)(?:pads?|lands?|lens|holes?|drill|cable|wire|tape|window|area)\W{0,3}$")
_TEXT_PITCH = re.compile(rf"(?i)(?<![\d.])(?<!\d,)({_NUM})\s*mm[\s-]*(?:pitch|raster)(?!\W{{0,3}}(?:ribbon|cable|wire|row))|"
                         rf"(?:pitch|raster)\s*[:=]?\s*(?:of\s*)?({_NUM})\s*mm\b")
# a footprint's own name gives it as P2.54mm (KiCad), P2.54 (EasyEDA) or P2_54 (Altium libraries)
_NAME_PITCH = re.compile(r"(?<![A-Za-z0-9.])P(?:(\d{1,2}(?:\.\d{1,3})?)mm|(\d{1,2}[._]\d{2}|\d\.\d))(?![\dA-Za-z.])")
_SERIES_ALIAS = {"PCC": ("ETQP",)}                    # Panasonic's PCC lands carry ETQP part numbers


def _f(text):
    return float(str(text).replace(",", "."))


def _near(a, b):
    return abs(a - b) <= max(0.12 * max(a, b), 0.35)


def _lead_spacings(name):
    """What the spacing of a standard land's leads can be called when its name does not say it, smallest first (TO-92_Inline:
    1.27): from one lead to the next in a row, past the middle one where the tab carries its number too (a DPAK's is often
    cut off), and half of that in a package of three (a SOT-23 goes by 1.9 and by 0.95). [] for a land of two pads (a
    diode, a chip: no row) and one the table does not have."""
    from . import easyeda_check as EK, stdparts as SP
    pads = EK._standard(name) if name in SP.packages() else ()
    numbers, gaps = [p[0] for p in pads], set()
    if len(set(numbers)) < 3:
        return []
    for some in (pads, [p for p in pads if numbers.count(p[0]) == 1]):
        for along, across in ((1, 2), (2, 1)):
            for row in {round(p[across], 2) for p in some}:
                at = sorted({round(p[along], 3) for p in some if round(p[across], 2) == row})
                gaps |= {round(b - a, 3) for a, b in zip(at, at[1:])}
    return sorted(gaps) + ([g / 2 for g in sorted(gaps)] if len(set(numbers)) == 3 else [])


def land_text_clash(st, item, ln):
    """'footprint: ...' when the BOM line's own description or value contradicts the land its footprint names, or the
    land is one maker's series and the part number is another's (2026-12-06, ready parts of real BOMs checked against
    their makers' packages: a Phoenix 5.08 mm block on the P5.00mm land, a 4.5x4.1 mm power inductor on L_0402, a
    Coilcraft MSS7341 on Taiyo Yuden's NR-60xx land). Four narrow checks, each only where both sides say it in so
    many words (a correct part held is the cost of a wide one):
    - pitch: 'N mm pitch' in the text, or the one in the footprint's name (P2.54), against the land name's _PNmm (any of
      them; 0.05 mm apart or more; not a ribbon cable's or a row's pitch); a standard land whose name gives none is asked
      by its pads, about the footprint's name alone (_lead_spacings; audit 2026-12-22: a BC337 on
      TO-92-3_L4.8-W3.7-P2.54-R was released with the 1.27 mm holes of the straight TO-92);
    - body: 'AxB mm' or 'AxBxC mm' in the text against a chip land's size (R_0603_1608Metric) or a generic inductor
      land's (L_10.4x10.4_H4.8): a clash only when no two of the text's numbers fit; a pad, hole or cable size is
      not a body. Packages, connectors, crystals and can capacitors are not judged (lead span, pin counts, heights);
    - connector: another kind of connector, another series or pitch than its land's name has (part_kinds.other_connector);
    - series: an inductor land named L_<maker>_<series> against a part number that starts with letters and does not
      hold the series' letters (an order code that starts with a digit, Würth's or Murata's, is not judged)."""
    from . import stdparts as SP
    from .bom_triage import package_cells
    from .part_kinds import other_connector
    built = _named_land(st.get("footprint"))
    if not built:
        return None
    texts = [str(t) for t in (ln.get("description"), ln.get("value")) if str(t or "").strip()]
    pitches, near = [float(x) for x in re.findall(r"_P(\d+(?:\.\d+)?)mm", built)], 0.05
    said = [(t, [_f(a or b) for a, b in _TEXT_PITCH.findall(t)]) for t in texts] if pitches else []
    if not pitches and _land_source(st.get("footprint")) and not _own_named(st.get("footprint")):
        pitches, near = _lead_spacings(built), 0.105                   # (a table land's pads may stand a tenth further out)
    for cell in (SP._strip_lib(str(c or "")) for c in (ln.get("footprint"), *(c for _, c in package_cells(ln)))):
        said.append((cell, [float((a or b).replace("_", ".")) for a, b in _NAME_PITCH.findall(cell)]))
    for t, mm in said:
        if mm and pitches and not any(abs(x - p) < near for x in mm for p in pitches):
            return (f"footprint: the land built is {built} ({pitches[0]:.2f} mm pitch) but the BOM line says "
                    f"{mm[0]:.2f} mm pitch ({t[:60]!r}): check which part the line is")
    for t in texts if _number_of(ln) else ():                              # (connectors.py asks every word of a line with no number)
        if other := other_connector((st.get("footprint") or {}).get("source"), t):
            return f"footprint: the land built is {built} but the BOM line says the part is {other} ({t[:60]!r}): check which part the line is"
    body = []
    size = SP.chip_size(built, strict=True)
    if size and not str(size).startswith("conflict") and len(SP.IMP2MET.get(size, "")) == 4 and size != "3640":
        met = SP.IMP2MET[size]
        body.append((int(met[:2]) / 10, int(met[2:]) / 10))
    m = re.match(r"L_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(?:mm)?(?:_|$)", built)
    if m:
        body.append((float(m.group(1)), float(m.group(2))))
    if body:
        for t in texts:
            said = [[_f(x) for x in g.groups() if x] for g in _TEXT_DIMS.finditer(t) if not _NOT_BODY.search(t[:g.start()])]
            pairs = [(a, b) for nums in said for i, a in enumerate(nums) for b in nums[i + 1:]]
            if pairs and not any(_near(min(x), min(y)) and _near(max(x), max(y)) for x in pairs for y in body):
                a, b = pairs[0]
                return (f"footprint: the land built is {built} but the BOM line says the part is {a:g}x{b:g} mm "
                        f"({t[:60]!r}): check which part the line is")
    cat = str(item.get("folder") or "").replace("\\", "/")
    raw = str(_par(item).get("Manufacturer Part Number") or "").strip()
    mpn = re.sub(r"[^A-Z0-9]", "", raw.upper())
    if "Inductors" in cat.split("/") and built.startswith("L_") and re.match(r"[A-Z]{2}", mpn):
        parts = built[2:].split("_")
        head = parts[0].split("-", 1) if re.search(r"\d", parts[0]) else [parts[0]]
        if re.fullmatch(r"[A-Za-z][A-Za-z-]*", head[0]):                 # a maker's name first, not a size
            series = next((t for t in head[1:] + parts[1:] if re.search(r"\d|xx", t)), "")
            stem = re.match(r"[A-Za-z]{2,}", series)
            if stem:
                want = "".join("." if c == "x" else re.escape(c.upper()) for c in stem.group(0))
                if not re.search(want, mpn) and not mpn.startswith(_SERIES_ALIAS.get(stem.group(0).upper(), ("\0",))):
                    return (f"footprint: the land built is {built}, made for the {series} series, but the part number "
                            f"{raw} is not of that series: compare with the datasheet land pattern")
    return None


def side_looking_clash(st, item, ln, row):
    """'footprint: ...' when a part got the plain chip land of its size (from any source: KiCad's library reads no
    description) and the BOM or the part search calls it side-looking or reverse-mount ('LED GREEN CLEAR 0603 R/A SMD'):
    such a part has a land of its own."""
    from . import stdparts as SP
    fp = st.get("footprint") or {}
    built = str(fp.get("origin") or fp.get("source") or "").split(":")[-1]
    if not re.fullmatch(r"(?:R|C|L|D|LED|Fuse)_\d{4,5}_\d{4}Metric(?:_Pad[\d.x]+mm_HandSolder)?", built):
        return None
    for where, text in (("BOM description", ln.get("description")), ("BOM description", item.get("description")),
                        ("BOM value", ln.get("value")), ("part search description", (row or {}).get("src_description"))):
        said = SP.DESC_LAND.search(str(text or ""))
        if said:
            return (f"footprint: the land built is the plain {built} but the {where} says {said.group(0)!r}: such a part "
                    "has a land of its own, compare it with the datasheet")
    return None


_SURFACE = re.compile(r"(?i)(?<![\w-])(?:surface[- ]?mount(?:ed|ing|able)?|smd|smt)(?![\w-])|贴片|贴装")
_HOLES = re.compile(r"(?i)(?<![\w-])(?:through[- ]?holes?|thru[- ]?holes?|tht|pth)(?![\w-])|插件|直插|通孔")
_LEADS = re.compile(r"(?i)(?<![\w.,/+-])(\d{1,3})(?:[- ]?(?:pins?|leads?)(?![\w-])(?! ?(?:gpio|i/?os?\b|ports?|expander|headers?|conn\w*|sockets?|cables?|fans?|plugs?|jacks?|buttons?|display|lcd|interface|bus|out))|脚)")

# a chip's package by its number of leads: 'SOT-23-5', 'SOIC-8', '16-TSSOP'
_PACKED = re.compile(r"(?i)(?<![a-z\d])(?:(?:(?:T?SOT|SC)-?\d{2,3}-|(?:SOIC|SO|H?[TQMV]?S?SOP|[A-Z]{0,2}(?:QFN|DFN|QFP|SON|BGA|LGA)|P?DIP)-?)(\d{1,3})|(\d{1,3})-(?:SOIC|SO|H?[TQMV]?S?SOP|[A-Z]{0,2}(?:QFN|DFN|QFP|SON|BGA|LGA)|P?DIP))(?![a-z\d])")


def land_leads(text):
    """{"leads": [the numbers of leads a land may be said to have], "holes": "all", "none" or "some"} of a .kicad_mod text: its numbered pads,
    without a big middle one or with a tab that carries another's number, the highest number where one is left out, every pad of a switch.
    A surface pad's vias are no holes, a shield's or a peg's plated ones are ("some")."""
    by, copper = {}, [p for p in sexpr.pads(sexpr.parse(text)) if p["type"] != "np_thru_hole" and any("Cu" in str(lay) for lay in p["layers"])]
    for p in copper:
        by.setdefault(str(p["number"]).strip(), []).append(p)
    grid = len({n[0] for n in by if re.fullmatch(r"[A-Z]\d{1,2}", n)}) > 5                    # (G1 is a ball there, no peg)
    pins = {n: ps for n, ps in by.items() if n and (grid or not _MECH_PAD.fullmatch(n))}
    if not pins:
        return {}
    drilled = {n for n, ps in by.items() if all(p["type"] == "thru_hole" for p in ps)}
    sizes = sorted(max(p["w"] * p["h"] for p in ps) for ps in pins.values())
    n = len(pins)
    leads = {n, sum(len(ps) for ps in pins.values()), *([n - 1] if sizes[-1] > 2 * sizes[len(sizes) // 2 - 1 if n % 2 == 0 else len(sizes) // 2] or n % 2 and n > 3 else []),
             *([n + 1] if any(len(ps) > 1 for ps in pins.values()) else []), *([max(map(int, pins))] if all(p.isdecimal() for p in pins) else [])}
    return {"leads": sorted(leads - {0}), "holes": "all" if set(pins) <= drilled else "some" if drilled else "none"}


def leads_clash(st, ln, before=()):
    """'footprint: ...' when the BOM line's words or a column of its own ('Pins: 14', 'Mounting Type: Through Hole') give the part another number of
    leads than the land built has, or holes where every pad is a surface one (or the other way round). Of 16,758 lines of 589 real lists 67 name
    a number and 940 how it is mounted: none that was released is another. A connector's contacts are _positions_clash's, a crystal's _crystal_clash's.
    before: what the other checks said of this line, one of which may have named the other part already."""
    from . import param_columns as PC
    from .bom_triage import line_cells
    from .part_kinds import before_use
    fp = st.get("footprint") or {}
    built, lib = _named_land(fp) or "the datasheet's", _named_lib(fp)
    texts = [(t, before_use(t)) for t in (str(ln.get("description") or ""), str(ln.get("value") or ""))]
    texts += [(f"{head.strip()}: {cell.strip()}", PC.says(head, cell) or (cell if PC.only_mounting(cell) else "")) for role, head, cell in line_cells(ln) if role in ("said", "admin")]
    for shown, said in texts:
        smd, tht = bool(_SURFACE.search(said)), bool(_HOLES.search(said))
        if smd != tht and fp.get("holes") == ("all" if smd else "none"):
            return (f"footprint: the land built is {built} ({'through hole' if smd else 'surface mount'}) but the BOM line says "
                    f"{'surface mount' if smd else 'through hole'} ({shown[:60]!r}): check which part the line is")
        many = {int(n) for n in _LEADS.findall(said)} - {0, 1}
        if not many and fp.get("leads") == [2] and not any(str(c or "").startswith("part kind: ") for c in before):       # (package_clash compares a chip's)
            many = {int(a or b) for a, b in _PACKED.findall(said)} - {0, 1, 2}
        own = {*(fp.get("leads") or ()), *map(int, re.findall(r"-(\d{1,3})(?=[-_]|$)", built))}         # (a PowerPAK_SO-8 has 5 numbers)
        if many and fp.get("leads") and not many & own and not re.match("Connector|TerminalBlock|Crystal|Oscillator", lib):
            return (f"footprint: the land built is {built} ({fp['leads'][0] if len(fp['leads']) == 1 else ' or '.join(map(str, fp['leads']))} pins) but the BOM line says "
                    f"{min(many)} pins ({shown[:60]!r}): check which part the line is")
    return None


def _clashes(st, item, ln, row, kind, remarks=True):
    """Every source-clash note for a built part; a check that fails on an odd line holds the part (never stops the
    run). remarks: the line's other cells are read too (remark_clash asks these same checks what one says)."""
    out = []
    for name, f, args in (("package", package_clash, (st, item, ln, row, kind)),
                          ("land kind", land_kind_clash, (st, item)), ("part kind", kind_clash, (item, ln, row)),
                          ("symbol kind", symbol_clash, (st, row, ln)),
                          ("part words", words_clash, (st, item, ln, row)), ("part's name", called_clash, (st, ln, out)),
                          ("part figures", figure_clash, (st, ln)), ("part name", other_part_clash, (st, ln)),
                          ("designator", designator_clash, (st, ln)), ("schematic symbol", drawn_clash, (st, ln)),
                          *([("remark", remark_clash, (st, item, ln, row, kind))] if remarks else []),
                          ("land size", land_text_clash, (st, item, ln)), ("leads", leads_clash, (st, ln, out)),
                          ("mounting", side_looking_clash, (st, item, ln, row)),
                          ("value", value_clash, (item, ln, row)), ("rating", rating_clash, (item, ln, row, st)),
                          ("maker", maker_clash, (ln, row)), ("ordering letters", order_code_clash, (st, ln, row)),
                          ("LCSC number", lcsc_clash, (item, ln, row))):
        try:
            out.append(f(*args))
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            out.append(f"check: the {name} check could not read this line ({type(e).__name__}): check the part by hand")
    if any(" V out but the text of KiCad symbol " in str(c) for c in out):          # (said once: 'says 5V but the text ... says nothing of it')
        out = [c for c in out if not re.match(r"part kind: the BOM line says [\d.,]+ ?V\w* but the text of KiCad symbol .* says nothing of it", str(c))]
    return out


def connector_lines(st, item, ln):
    """(footprint, None) when a plug, socket or pin header with no part number may go out on the footprint built (its source): every line of
    the part names it and holds no word but those connectors.doubts knows. Else (None, all the words they hold; "" when the reader holds one
    of them itself); (None, None) for any other part. The release check goes by it (named_connector)."""
    from . import connectors as CN
    fp = st.get("footprint") or {}
    f = None if _mpn_of(item) else CN.pair((st.get("symbol") or {}).get("source"), fp.get("source"), fp.get("attr") or "")
    if not f:
        return None, None
    said, seen = {}, []                                           # {what is wrong with it: {cell: [word]}}
    for x in (ln, *(x for x, _ in ln.get("other_lines") or ())):
        try:
            found = CN.doubts(x, f)
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            return None, f"the line's words could not be compared with the footprint ({type(e).__name__})"
        if ("", "") in found:
            return None, ""
        for head, word in found:
            if word in seen:
                continue
            seen.append(word)
            if len(seen) < 13:
                which = "is not the whole name of KiCad's footprint" if head == "Footprint" else "nobody has looked up" if head in CN.NUMBERS else \
                    "the footprint's name does not"
                cell = head + " of the list" if head.startswith("row ") else head if head == "another line" or head.startswith("the title ") else \
                    f"the {head} cell" + ("" if x is ln else f" of {str(x.get('designator') or '?')[:40]}")
                said.setdefault(which, {}).setdefault(cell, []).append(repr(word))
    if not seen:
        return fp["source"], None
    more = [f"{len(seen) - 12} more words like these ({zlib.crc32(' '.join(seen).encode()):08x})"] if len(seen) > 12 else []     # (another one there asks again)
    return None, "; ".join([" and ".join(f"{cell} says {', '.join(ws)}" for cell, ws in at.items()) + f", which {which}" for which, at in said.items()] + more)


def _names_package(text, diode, kind):
    """True when a text names a package: a chip size, a table land, an IC outline, a plain pin header's rows and pitch."""
    from . import stdparts as SP
    text = str(text or "").strip()
    if not text:
        return False
    size = SP.chip_size(text)
    return bool(size and not str(size).startswith("conflict")) or bool(_lands_named(text, diode, kind=kind)) \
        or bool(_families_named(text)) or bool(SP.header_land(text))


def _names_built(text, built, diode, kind):
    """True only when a text names the very land built: the same chip size, the land among the table lands it names
    (or one with the same pads / outline), an IC outline of the same kind, pin count, width or body and exposed pad,
    the same plain pin header. Review 2026-12-06: a text that names another package, or one the tables cannot
    compare ('2-PLCC', '2-SMD', '24-TBGA'), names nothing here."""
    from . import stdparts as SP
    text = str(text or "").strip()
    if not text or not built:
        return False
    chip = SP.chip_size(built, strict=True)
    if chip and not str(chip).startswith("conflict"):
        said = SP.chip_size(text)
        return bool(said) and said == chip and not _families_named(text)
    if SP.header_land(text) == built:
        return True
    if built in SP.TANT_LAND.values():             # a tantalum case: by its EIA code or case letter words
        return built.split("-")[1] in _tant_cases(text)
    if built in SP.packages():
        named = _lands_named(text, diode, kind=kind)
        if named and (built in named or any(SP._same_land([built, n]) or _same_outline(built, n) for n in named)):
            return True
    mine = _families_named(built)
    if mine:
        kind_, pins, width, body = mine[0]
        no_lead, ep = kind_ in ("QFN", "DFN"), "-1EP" in built
        for k2, p2, w2, b2 in _families_named(text):
            if k2 != kind_ or p2 != pins:
                continue
            if no_lead:
                if body and b2 and all(abs(x - y) <= 0.2 for x, y in zip(body, b2)):
                    return True
            elif not ep and (not width or not w2 or abs(width - w2) <= 0.2) and \
                    ({k2, kind_} not in ({"TSSOP", "MSOP"}, {"SSOP", "QSOP"}) or w2):
                return True                        # (an exposed-pad land: a text of the plain outline is not it)
    return False


def easyeda_case(row):
    """True when the triage's case text for the line came from EasyEDA's component (src_package_from "easyeda"): its
    own CAD package label, not a part search's listing. Review 2026-12-07: once EasyEDA builds last, the standard table
    built lands from that label alone and released them (SS14 on D_SOD-123 with no person and no second source), where
    EasyEDA's own build had been held. So it neither picks a standard land (case_from_search) nor confirms one
    (_search_confirms); a distributor's listing (DigiKey, Mouser, Nexar, the JLCPCB / LCSC search) still does."""
    return str((row or {}).get("src_package_from") or "").strip().lower() == "easyeda"


def _search_refuses(row, built):
    """Says when the part search's listing of this very part says it is not the plain part the land is for: its case
    text says so ('1206 (3216 Metric), 4 PC Pad', bom_triage's src_package_said; never the same as a listing with no case
    text, whose description may name the size), or the land has two pads and the listing counts other terminations (the
    4-terminal WSK2512's case is a plain '2512 (6332 Metric)') or describes an array, a 4-terminal resistor, a
    feed-through capacitor, a two-colour LED, or its part number is of a series that is always one
    (stdparts.not_two_pad: the listing may give the size alone) (audit 2026-12-21, P15). Then nothing else confirms the land.
    -> what it says, as package_clash words it, or ''."""
    from . import stdparts as SP
    from .search_land import dims
    case, desc, mpn = (str((row or {}).get(k) or "").strip() for k in ("src_package_said", "src_description", "src_mpn"))
    if SP.CASE_LEADS_TAB.search(case) and SP.case_text(SP.CASE_LEADS_TAB.sub("", case), desc):
        case = ""                                  # it only counts the leads beside the tab: compared with the land's own
        #                                            count (_outline_listed, stdparts.not_plain_land)
    ends = dims((row or {}).get("src_dims")).get("terminations", "")
    if not case and ends.isdigit() and ends != "2" and SP.two_ends(built):
        case = f"Number of Terminations: {ends}"
    if not case and not SP.not_two_ends(desc, built):
        what = SP.not_two_pad(mpn, built)
        return f"part number {mpn} names a part that is not the plain two-pad one ({what!r})" if what else ""
    return f"part search {'package' if case else 'description'} names a part that is not the plain two-pad one ({(case or desc)[:60]!r})"


def _measures(row, built, kind):
    """True when the measurements a part search gives of this part (an SMD can's diameter and height, a film box's body and
    lead spacing, a plain header's rows and pitch, a crystal's body: search_land.land) are the KiCad land built. A can's land
    of the same diameter whose name is within 1 mm of the height is that can's too (KiCad has 5.4, 5.8 and 5.9)."""
    from . import search_land as SL, stdparts as SP
    if not row.get("src_dims"):
        return False
    got, _ = SL.land(row.get("src_dims"), kind, row.get("src_description"), SP.kicad_names(), several=bool(row.get("src_several")))
    if not got:
        return False
    if got["rule"] == "can" and built in got["same"]:
        high = SL._one(SL.dims(row["src_dims"]).get("height"))
        return high is not None and abs(float(built.rsplit("x", 1)[-1]) - high) <= 1
    return built == got["pick"]


def _listed_case(row):
    """The part search's case text. A tab package's own ('TO-263-6, D2PAK (5 Leads + Tab), TO-263BA') is no case text
    (stdparts.case_text: its count is not the land's): it is kept beside it (src_package_said), and comes with the
    listing's measurements."""
    from . import stdparts as SP
    from .search_land import dims
    said = (str(row.get("src_package_said") or ""), dims(row.get("src_dims")).get("case", ""))
    return str(row.get("src_package") or "").strip() or next((t for t in said if SP.CASE_LEADS_TAB.search(t)), "")


def _listed_size(row):
    """The part search's name for the package when it says how large the body is, which the case text beside it does not ('16-QFN (4x4)' beside
    '16-VFQFN Exposed Pad'): two reads of a sister part's 3x3 mm drawing agreed, and the part went out (stress test 2026-12-23)."""
    text = "" if row.get("src_several") or easyeda_case(row) else str(row.get("src_package_device") or "")
    return text if re.search(r"\(\d+(?:\.\d+)?x\d+(?:\.\d+)?\)", text) else ""


def _outline_listed(case, device, built):
    """True when a listing names the outline of a land case_or_device_land has no table entry for: a leadless crystal's or
    oscillator's pads and body ('4-SMD (3.2x2.5)' on Crystal_SMD_3225-4Pin_3.2x2.5mm), a four-lead SOT-223 ('TO-261-4,
    TO-261AA' on either KiCad land of it) or a tab package's leads ('TO-263-6, D2PAK (5 Leads + Tab)' on
    TO-263-5_TabPin3: KiCad counts the leads alone); how the tab is numbered is the pin check's."""
    m = re.fullmatch(r"(?:Crystal|Oscillator)_SMD_.*?-?(\d)Pin_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", built)
    if m:
        d = re.fullmatch(r"(\d)-SMD(?:, No Lead)?\s*\((\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)\)", device)
        return bool(d) and re.match(rf"{m.group(1)}-SMD, No Lead\Z", case) is not None and d.group(1) == m.group(1) and \
            sorted(map(float, d.groups()[1:])) == sorted(map(float, m.groups()[1:]))
    if built in ("SOT-223", "SOT-223-3_TabPin2"):
        names = [n.strip().upper() for n in f"{case},{device}".split(",") if n.strip()]
        return bool(names) and all(re.fullmatch(r"SOT-?223(?:-[34])?|TO-?261-4|TO-?261AA", n) for n in names)
    m, leads = re.match(r"TO-(252|263)-(\d)(?!\d)", built), re.search(r"(?i)\((\d) leads? \+ tab\)", case)
    return bool(m and leads) and leads.group(1) == m.group(2) and \
        {"263" if n.group(1) else "252" for n in _TAB_NAME.finditer(case)} == {m.group(1)}


def _one_land(land, built):
    """True when land is the name of the land built, or of a table land with the same copper."""
    from . import stdparts as SP
    return bool(land) and (land == built or land in SP.packages() and built in SP.packages() and SP._same_land([built, land]))


def _search_confirms(row, built, diode, kind):
    """True when a part search's listing of this very part names the land built: the land its case and device
    package give (case_or_device_land, as the sources read them; a device package naming another land than the
    case gives none), or, when the listing has no package field, a description that names it (_names_built). A
    listing several makers share is not this part's, and one that refuses the plain land confirms nothing."""
    from . import stdparts as SP
    if not row or row.get("src_several") or easyeda_case(row):
        return False
    case, device = str(row.get("src_package") or "").strip(), str(row.get("src_package_device") or "").strip()
    if _measures(row, built, kind) or _outline_listed(_listed_case(row), device, built):
        return True                                # (asked first: every can is filed under 'Radial, Can', a refused case)
    if _search_refuses(row, built):
        return False
    if case or device:
        if built in SP.TANT_LAND.values():         # a tantalum: its EIA case ('2917 (7343 Metric)'), whatever height
            return _tant_cases(f"{case} {device}") == {built.split("-")[1]}
        return _one_land(case_or_device_land(case, device, kind), built)
    said = str(row.get("src_description") or "")
    wide = [f for f in _families_named(built) if f[0] == "SO" and f[2] and f[2] > 4.2]
    if wide and not any(f[2] for f in _families_named(said)):       # '8SOIC' alone is the narrow body as well: which width
        from .search_land import dims                               # is in the measurements, or not said
        said = dims(row.get("src_dims")).get("case") or ""
    return _names_built(said, built, diode, kind)


_SIZE_CELL = re.compile(r"(?i)[RCLDF]?[_ ]?(\d{4,5})(?:[_ ]?(\d{4})(?:M|Metric)?)?")     # '0603', 'R_0603', 'C0402_1005Metric'


def _size_cell(text):
    """True for a bare chip size code: a real imperial or metric one, or the two of one chip ('0402_1005Metric'). Any other
    number of 4, 5, 8 or 9 digits is a maker's part number (Wuerth 744043100, Molex 473460001, Keystone 5019)."""
    from . import stdparts as SP
    m = _SIZE_CELL.fullmatch(str(text or "").strip())
    if not m:
        return False
    a, b = m.groups()
    return SP.METRIC.get(b) == a or SP.METRIC.get(a) == b if b else a in SP.IMPERIAL or a in SP.METRIC


def _no_part_number(mpn, item, ln, kind=None):
    """True when the Manufacturer Part Number cell holds no maker's number (bom_triage.no_part_number: a word with no
    digit, a bare size code, a generic symbol's name), the line's own footprint text again, or a resistor's, capacitor's
    or inductor's bare value that is its Value too ('4700'). Nothing can look such a line up; like a line with no part
    number, the BOM is all there is. (A number that is also the line's Value is still a part number: ICs are written
    that way.)"""
    from .bom_triage import no_part_number
    m = str(mpn or "").strip()
    same = [str(t or "").strip().casefold() for t in (ln.get("footprint"), (item.get("footprint") or {}).get("kicad"))]
    value = kind in ("R", "C", "L") and bool(re.fullmatch(r"\d{4,5}", m)) and m == str(ln.get("value") or "").strip()
    return bool(no_part_number(m)) or _size_cell(m) or value or m.casefold() in {x for t in same if t for x in (t, t.split(":")[-1])}


def _bom_package_text(item, ln, diode, kind):
    """What on the BOM's own line names the part's package, as '<cell> <text>', or '': its footprint cell (any text
    there names a land), else a description or value that names one. A line that names none did not choose the land."""
    for w, t in (("footprint", ln.get("footprint")), ("footprint", (item.get("footprint") or {}).get("kicad"))):
        if str(t or "").strip():
            return f"{w} {str(t).strip()[:50]!r}"
    for w, t in (("description", ln.get("description")), ("value", ln.get("value"))):
        if _names_package(t, diode, kind):
            return f"{w} {str(t).strip()[:50]!r}"
    return ""


def _land_of_number(land_ref, mpn):
    """True when a word of a KiCad land's name after its maker's is this whole part number, its packing codes apart (CUI
    SJ-3523-SMT-TR on Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal, Keystone 1042 on BatteryHolder_Keystone_1042_1x18650): KiCad
    drew it from that part's drawing. A generic package's land is named after no part."""
    from . import package_text as PX
    lib, _, name = str(land_ref or "").rpartition(":")
    flat = lambda t: re.sub(r"[^A-Z0-9]", "", t.upper())
    toks = name.split("_")
    if lib.startswith("Package_"):
        return False
    mine = PX._forms(mpn) | {flat(str(mpn))}
    return any(flat(t) in mine and re.search(r"\d", t) and (len(flat(t)) >= 6 or len(flat(t)) >= 4 and
               not _size_cell(t) and re.fullmatch(r"[A-Z][A-Za-z-]{2,}", toks[k - 1] or "")) for k, t in enumerate(toks) if k)


def _names_part_only(text, mpn):
    """True for a footprint cell that names the land by this part's own number or series ('L_Bourns-SRN6045' for
    SRN6045-100M, 'JST_PH_S10B-PH-K_1x10_P2.00mm_Horizontal' for S10B-PH-K) and no package: it told the datasheet read
    nothing the part number does not. Another part's number there is a claim about the package like any other."""
    from . import package_text as PX, stdparts as SP
    flat = lambda t: re.sub(r"[^A-Z0-9]", "", str(t).upper())
    m = flat(mpn)
    toks = [flat(t) for t in re.split(r"[\s_:,;/]+|(?<=[a-z])-(?=[A-Z0-9])", str(text or ""))]
    return any(len(t) >= 5 and re.search(r"[A-Z]", t) and re.search(r"\d", t) and (m.startswith(t) or t.startswith(m) and len(m) >= 5)
               for t in toks) and not PX.mentions(str(text).replace("_", " "), True) and not SP.chip_size(text)


def _read_confirms(row, item, ln, mpn, shape):
    """What a part search or the part number says of the package a datasheet read found (st["read_package"],
    package_text.read_shape): True when it names it, False when it names another, None when neither says."""
    from . import mpn_decode as MD, package_text as PX
    if row and not row.get("src_several") and not easyeda_case(row):
        fields = [row.get("src_package"), row.get("src_package_device")]
        said = PX.names_read([t for t in fields if t] or [row.get("src_description")], shape)
        if said is not None:
            return said
    makers = [str(m or "").strip() for m in (ln.get("manufacturer"), (row or {}).get("src_manufacturer"),
                                             _par(item).get("Manufacturer"))]
    codes = [c[0] for m in dict.fromkeys(makers) if m for n in shape.get("pins") or () for c in [MD.ic_package(mpn, m, n)] if c]
    return True if codes and PX.names_read(codes[:1], shape) else None


def _listing_says_which(row, built, other, diode, kind):
    """True when a part search's listing of this very part says the land built and not the package KiCad's own description names (_says_which)."""
    return bool(row) and not (row.get("src_several") or easyeda_case(row) or _search_refuses(row, built)) and any(
        _says_which(row.get(k), built, other, diode, kind) for k in ("src_package", "src_package_device", "src_package_said", "src_description"))


def _mpn_names_package(st, item, ln, row, built, diode, kind, other=""):
    """True when the part number's own code names the land built: a chip size its maker's rule reads (RC0603...,
    LTST-C193...; only a maker the line or the part search names, review 2026-12-06), a thermistor / varistor
    series' size on a line of that kind, a tantalum case, an IC maker's ordering code whose package is the land
    built (TI 'DR' on a SOIC land, never on SOT-23-8). Its size code says nothing of the terminals, so not when the
    part search refuses the plain land (_search_refuses). other: the code must rule this package out too (_says_which)."""
    from . import stdparts as SP, mpn_decode as MD
    if _search_refuses(row, built):
        return False
    par = _par(item)
    mpn = par.get("Manufacturer Part Number", "")
    makers = [m for m in dict.fromkeys(str(m or "").strip() for m in (ln.get("manufacturer"), (row or {}).get("src_manufacturer"),
                                                                      par.get("Manufacturer"))) if m]
    chip = SP.chip_size(built, strict=True)
    if chip and not str(chip).startswith("conflict"):          # (no maker named anywhere: mpn_size's own no-maker rule)
        return any(SP.mpn_size(mpn, m)[1] == chip for m in makers or [""]) or \
            ((st.get("kind") or kind) in SENSOR_KINDS and SP.sensor_size(mpn) == chip)
    if built in SP.TANT_LAND.values():
        d = MD.decode(mpn)
        return bool(d and d["kind"] == "CP" and d.get("case") and d["case"].split("-")[0] == built.split("-")[1])
    pins = _built_pins(built)
    code = next((c for m in makers if pins and (c := MD.ic_package(mpn, m, pins))), None)
    if not code or not _names_built(code[0], built, diode, kind) or \
            other and not _says_which(re.sub(r"\b\d+-(?=[A-Z])", "", code[0]), built, other, diode, kind):      # (its count is the land's own)
        return False
    # the code names the outline, not how many leads (TI's D is SOIC-8, -14 and -16): never against a listing's count
    texts = [(row or {}).get(k) for k in ("src_package", "src_package_device")] if not (row or {}).get("src_several") else []
    mine = next(iter(_families_named(built)), None)
    if mine and mine[2] and any(f[:2] == mine[:2] and f[2] and abs(f[2] - mine[2]) > 0.2 for t in texts for f in _families_named(t)):
        return False                               # (its case says 3.90 mm where the land is the 5.3 mm one)
    return any(_names_built(t, built, diode, kind) for t in texts) or not any(_names_package(t, diode, kind) for t in texts)


# pad numbers of a shield, a peg's ring or a mounting pad: no pin of the part
_MECH_PAD = re.compile(r"(?i)(?:MP|SH|S|G|MH|SHIELD|CASE)\d*")


def listing_clash(st, item, row, text, ln=None):
    """What a part search's listing of this part number says against the footprint built (its .kicad_mod text), as a
    'package: ...' note, or None: another mounting, another number of contacts or pitch, or, for pads built from a
    datasheet read, another form of the leads. Nothing is compared where a slot's angle cannot be told (land_holes)."""
    try:
        pads = land_holes(text)
    except ValueError:
        return None
    return mounting_clash(st, item, row, pads) or contacts_clash(st, item, row, pads) or spacing_clash(st, item, row, pads) \
        or form_clash(st, item, row, pads, ln)


def _not_built(st, item, said, who=""):
    who = who or f"the part search's listing of {str(_par(item).get('Manufacturer Part Number') or '').strip()}"
    return (f"package: {who} says {said}, which is not the land built "
            f"({(st.get('footprint') or {}).get('source')}): compare the land with the datasheet, then pick the right footprint "
            "or release the part yourself")


def _formed_words(item, ln, row):
    """(who says it, the text) of each text beside the case that calls a part's leads formed, on the line and in its listing."""
    from . import stdparts as SP
    said = ("", (row or {}).get("src_description")), ("the BOM description", (ln or {}).get("description")), ("the BOM footprint", (ln or {}).get("footprint"))
    return [(who, str(t)) for who, t in said if SP.FORMED.search(str(t or ""))]


def form_clash(st, item, row, pads, ln=None):
    """'package: ...' when the listing names formed leads, a long body or more leads beside the tab than a land built from
    a datasheet read shows (stdparts.not_the_form_read), or the words beside the case say a TO-92's leads are formed;
    package_unconfirmed asks it of the lands of the table."""
    from . import stdparts as SP
    row, fp = row or {}, st.get("footprint") or {}
    if not str(fp.get("source") or "").startswith("datasheet:"):
        return None
    if _two_holes(row, pads):                         # (its lead spacing says which form it is: spacing_clash)
        return None
    name, pads = (st.get("read_package") or {}).get("name"), [p for p in pads if str(p[0]).strip()]
    said = "" if row.get("src_several") or easyeda_case(row) else str(row.get("src_package_said") or "")
    texts = [("", said, said)] if said else []
    if re.search(r"(?i)\bTO-?_?(?:92|226)", f"{name} {(st.get('maker_land_from') or {}).get('source')}"):
        texts += [(who, t, "TO-92 " + SP.FORMED.search(t).group(0)) for who, t in _formed_words(item, ln, row)]
    for who, said, asked in texts:
        if form := SP.not_the_form_read(asked, name, pads):
            return _not_built(st, item, f"{form} ({said[:80]!r})", who)
    return None


def mounting_clash(st, item, row, pads):
    """'package: ...' when a part search lists this part number as surface mount only and every pad of the footprint built
    is drilled, or as through hole only and no pin has a drilled pad alone: the maker sells both forms of many
    connectors, switches and capacitors, one number apart and on one sheet. Asked of a land from any source. Pegs' bare
    holes are no pads, and a land with both kinds of pads clashes with neither word."""
    from .search_land import dims
    row = row or {}
    said = "" if row.get("src_several") else dims(row.get("src_dims")).get("mounting") or ""
    smd, tht = bool(re.search(r"(?i)surface\s*mount", said)), bool(re.search(r"(?i)through[\s-]*hole", said))
    if smd == tht:
        return None
    pins = {}                                         # a number with one surface pad is a surface pin (thermal vias, its tab)
    for p in pads:
        n = str(p[0]).strip()
        if n and not _MECH_PAD.fullmatch(n):
            pins[n] = pins.get(n, True) and bool(p[6] and p[7])
    if not pins or not (all(pins.values()) if smd else not any(pins.values())):
        return None
    return _not_built(st, item, f"{'surface mount' if smd else 'through hole'} ({said!r})")


def _two_holes(row, pads):
    """(the lead spacing a listing gives a two-lead part, the distance of the two drilled pads built), or None."""
    from .search_land import dims, _one
    said = _one(dims((row or {}).get("src_dims")).get("lead_spacing"))
    two = [p for p in pads if str(p[0]).strip()]
    if not said or (row or {}).get("src_several") or len(two) != 2 or two[0][0] == two[1][0] or not all(p[6] and p[7] for p in two):
        return None
    return said, math.hypot(two[0][1] - two[1][1], two[0][2] - two[1][2])


def spacing_clash(st, item, row, pads):
    """'package: ...' when a listing's lead spacing is not the distance of a two-lead part's holes: capacitors of one series
    and body are sold with straight and with formed leads (2.5 and 5 mm), a letter apart."""
    got = _two_holes(row, pads)
    if not got or abs(got[0] - got[1]) <= 0.3:
        return None
    return _not_built(st, item, f"a lead spacing of {got[0]:g} mm (the footprint has {got[1]:.3g})")


def contacts_clash(st, item, row, pads):
    """'package: ...' when a part search counts a board connector's positions, or gives its pitch, and the footprint built
    has another: a series sheet lists every size in one table, and two reads can take the same wrong
    row. Asked of a listing that gives both numbers. Pads with a letter in their number (MP, SH) are no positions; a DIP
    switch, listed without a connector type, has two pads a position; the pitch is looked for between neighbours along
    either side, so staggered rows show theirs."""
    from .search_land import dims, _one
    row = row or {}
    d = {} if row.get("src_several") else dims(row.get("src_dims"))
    said, pitch = re.fullmatch(r"\s*(\d{1,3})\s*", d.get("positions") or ""), _one(d.get("pitch"))
    if not said or not pitch:
        return None
    named = [str(p[0]).strip() for p in pads]
    pads = [p for p, n in zip(pads, named) if n.isdigit()]
    if not pads or any(n and not n.isdigit() and not _MECH_PAD.fullmatch(n) for n in named):   # (a USB-C's A1 to B12)
        return None
    by = {}                                           # a number's pads, the biggest first (a power pad's thermal vias share its number)
    for p in sorted(pads, key=lambda p: -p[3] * p[4]):
        by.setdefault(str(p[0]).strip(), []).append(p)
    size = lambda p: tuple(sorted((round(p[3], 1), round(p[4], 1))))
    have, want, sizes = len(by), int(said[1]), [size(g[0]) for g in by.values()]
    alike = max(sizes.count(z) for z in sizes)        # (numbered tabs, a card's detect pins, power pins: another size of pad)
    last = max((int(n) for n in by if n.isdigit()), default=0)          # (a polarized one numbers past its missing contacts)
    both = max(sum(size(p) == z for p in pads) for z in set(sizes))     # (an edge card's two sides, one number for both)
    loaded = re.fullmatch(r"\s*(\d{1,3})\s*", d.get("loaded") or "")
    right = {want, int(loaded[1]) if loaded else want} | (set() if d.get("connector") or d.get("contact") else {2 * want})
    steps = set()
    for k in (1, 2):                                  # between their biggest pads, or their middles (a pole with several pins)
        for at in (sorted(g[0][k] for g in by.values()), sorted((min(p[k] for p in g) + max(p[k] for p in g)) / 2 for g in by.values())):
            steps |= {b - a for a, b in zip(at, at[1:]) if b - a > 0.1}
    rows = re.fullmatch(r"\s*(\d{1,2})\s*", d.get("rows") or "")
    if have not in right and not (have > want and alike in right) and both not in right and last not in right:
        what = f"{want} positions (the footprint has {have})"
    elif steps and have > (2 if not rows else int(rows[1])) and not any(abs(s - pitch) <= 0.02 for s in steps):
        what = f"a pitch of {pitch:g} mm (the footprint has {min(steps):.3g})"
    else:
        return None
    return _not_built(st, item, what)


# another package's word than a small outline's, a quad's or a DIP's that _families_named does not read: 'DIL-14', 'CERDIP', 'PLCC-28', 'SOT-23', 'WLCSP'
_ANOTHER = re.compile(r"(?i)(?<![A-Z])(?:(?P<dip>[A-Z]{0,3}DI[LP]|CERDIP)|[A-Z]?SI[LP]|ZIP|SOJ|[A-Z]{0,2}LCC|[A-Z]{0,3}[BL]GA|[A-Z]{0,3}CSP|WLP|T?SOT|SOD|SC[-_ ]?\d\d|TO-\d|(?-i:TO)[_ ]?\d{2,3}|D2?PAK)"
                      r"(?![A-Z])")


def _gives_body(text, built, pitch=False):
    """True when a text says how large the body of this land is and names no other size: '16-SOIC (0.154", 3.90mm Width)', 'SOIC-16N', 'SOIC-16 150mil',
    'TQFP-100 12x12'. 'SOIC-16' alone is what lists and part searches write for a wide one too, '4 mm clearance' is no width, '(12x12, 14x14)' says two.
    pitch: the other package is as wide and differs in the length and the pitch, so one of those two is asked for ('TSSOP-20 P0.65')."""
    _, _, width, body = _families_named(built)[0]
    near = lambda x, *have: any(h and abs(x - h) <= 0.3 for h in have)
    pairs = [sorted(map(float, m.groups())) for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?) ?[x\u00d7*] ?(\d+(?:\.\d+)?)(?![\d.])", text.replace("_", " "), re.I)]
    pairs = [p for p in pairs if p[1] >= 1.3]                          # (no 0.5 x 1.2 mm of a pad)
    wide = [f[2] for f in _families_named(text) if f[2]] + [float(x) * 0.0254 for x in re.findall(r"(?i)(?<![\w.])(\d{3}) ?mil(?![a-z])", text.replace("_", " "))]
    if any(not body or not (near(a, min(body)) and near(b, max(body))) for a, b in pairs) or not all(near(w, width, *(body or ())) for w in wide):
        return False
    if pitch:
        said, mine = ({float(x) for x in re.findall(r"(?<![\d.])0?\.\d+", t)} for t in (text, built))
        return said == mine if said else bool(pairs)
    narrow = _SO_NARROW.search(text) and not re.search(r"(?i)(?<![a-z])(?:wide|WB)(?![a-z])", text)
    return bool(pairs or wide or narrow)


def _names_another(text, built, other, diode, kind):
    """True when a text names a package that is not the land built: the one of KiCad's own description (other) in its words, another body width, or an outline,
    a count of leads or a land that the text does not give the land built beside."""
    plain, dk, mine = _plain_counts(text), "D" if diode else kind, next((f[0] for f in _families_named(built)), None)
    return any(re.search(rf"(?<![A-Za-z\d]){re.escape(o)}(?!\d)", t) for o in other.split("/") for t in (text, plain)) or _other_width(text, built) or \
        bool(mine) and any(not (mine == "DIP" and w["dip"]) for w in _ANOTHER.finditer(text)) or \
        _names_package(plain, diode, dk) and not (_names_built(plain, built, diode, dk) or cell_names_land(text, built, kind) or
                                                  built in _lands_named(plain, diode, kind=dk, may=True))


def _says_which(text, built, other, diode=False, kind=None):
    """True when a text names the land built and leaves no room for the package KiCad's own description names (other: says_other_package): it names one
    outline, and gives of what the two differ in the land's own and nothing else: the count of leads ('TSSOP' is TSSOP-20 and TSSOP-28, 'DPAK' has 3 leads
    or 5), the size of the body ('TQFP-100' is 12 and 14 mm wide), the pitch (a TVSOP-20 is a TSSOP-20 with 0.4 mm)."""
    from .altium_export import _ipc_land
    raw = str(text or "").strip()
    raw = re.sub(r"(?i)(?<=\d) ?mm(?= ?[x\u00d7*] ?\d)", "", _ipc_land(raw) or raw)                          # ('12 mm x 12 mm')
    text, mine = _plain_counts(raw), next((f[:2] for f in _families_named(built)), None)
    if _other_count(text, built) or _names_another(raw, built, other, diode, kind):
        return False
    m = re.fullmatch(r"an? (\d+)-pin (\w+) outline(?: [\d.x]+ mm(?: wide)?)?|SO(?:IC|P)?-?(\d+)W|TVSOP-?(\d+)", other)
    theirs = (("SO", int(m[3])) if m[3] else ("TSSOP", int(m[4])) if m[4] else (m[2], int(m[1]))) if m else None
    if mine:                                       # with its count of leads, or the outline alone where the other is no such outline
        said = _families_named(text)
        if any(f[:2] != mine for f in said) or not said and mine[0] not in _bare_families(text):
            return False
        if mine == theirs:
            return bool(said) and _gives_body(raw, built, bool(m[4]))
        return bool(said) or not theirs or theirs[0] not in _bare_families(text)
    same = re.match(r"(T?SOT|TO)-(\d{2,3})(?:-(\d))?(?!\d)", built)                 # one outline with another count of leads: TSOT-23-5, TSOT-23-6
    if same and re.search(rf"\b{same[1]}-{same[2]}(?!\d)", other):
        return set(re.findall(rf"(?<![A-Za-z]){same[1]}-?{same[2]}-(\d)(?!\d)", text)) == {same[3] or "3"}
    if other in _TWO_MAKERS and (not re.search(_TWO_MAKERS[other][0], text) or re.search(_TWO_MAKERS[other][1], text)):
        return False
    lands = lambda t: _lands_named(t, diode, kind=kind, may=True)
    return (_names_built(text, built, diode, kind) or cell_names_land(raw, built, kind)) and not (lands(text) - {built}) & lands(other)


def _list_names_land(ln, land, kind, diode, other):
    """True when the list's own line says that the part comes on this KiCad land and not in the other package (_says_which): a footprint or package
    cell, or its description or value. Not a cell that is KiCad's own name of the land: a list made with KiCad has that from the symbol."""
    from . import stdparts as SP
    from .bom_triage import package_cells
    built, cells = land.split(":")[-1], [str(ln.get("footprint") or "").strip(), *(str(c or "").strip() for _, c in package_cells(ln))]
    copied = {land, *([built] if re.search(r"\dmm", built) else [])}
    words = [str(ln.get(k) or "").strip() for k in ("description", "value")]
    if any(len(t) > SP.TEXT_MAX or _names_another(t, built, other, diode, kind) for t in cells + words if t):
        return False                               # (it names both)
    said = [c for c in cells if c and c not in copied and cell_names_land(c, built, kind)] + [t for t in words if _names_built(t, built, diode, "D" if diode else kind)]
    return any(_says_which(t, built, other, diode, kind) for t in said)


def package_unconfirmed(st, item, ln, row, kind, pdf=None, unnumbered=False, pair=None):
    """'package: ...' when a part with a maker part number was built on a land that only its own BOM line names, and nothing
    independent says the BOM is right. New real BOMs 2026-12-06: B130LAW-7-F (a SOD-123 part) built on the BOM's SOD-323,
    SS34FA on SMC, an 0603 land for a 1206 fuse; the BOM was wrong about its own part and no rule could know. Oliver
    12-06: hold every such part and say that this is the reason.
    Asked of a KiCad or standard land, and of a land built from the datasheet read: the read (and the second read) is told
    the BOM's package, so on a sheet of several packages two reads that agree are the BOM agreeing with itself.
    Confirmed, so not held:
    - a part search listing of this part that names the land built (_search_confirms, _read_confirms), or gives its
      outline (case_fits_land) while the datasheet read's own numbers name that land, exposed pad included;
    - the part number's own size or package code when it names that land;
    - KiCad's own symbol-and-land pair (also when the BOM names the land that KiCad's symbol, or the symbol in the user's
      own library, carries in its Footprint property), or its land named after this very part. Not the land of a near match
      that a person replaced (replaced_guess), nor of a symbol whose own description names another package
      (says_other_package): those are asked about where the BOM names no package too;
    - a bridge case the datasheet's own words name (KiCad's land for it, built from the read: stdparts.bridge_rescue checks
      the BOM names no other case and the read's body is the case's);
    - a row of the part's own datasheet lists the part number with the package built, size variant included
      (pdf: () -> (its bytes, link), asked last; _datasheet_confirms).
    Not asked: a line with no part number, or whose part number cell holds none (_no_part_number: the BOM is all there is;
    unnumbered: the rules require no part number, so nothing else would hold it: asked of all but a resistor, capacitor or
    inductor, or an SMCJ33CA in the Value cell alone was released, audit 2026-12-21, U8), another source's land (EasyEDA, the user's library: their own checks), a line that names no package itself (the land
    came from the part search, the part number, KiCad or the sheet), a part already held for its footprint. The note says
    which case it is: no part search ran (a key helps), the listing names another or no comparable package, several makers
    list the number, no listing was found, a do-not-populate line is never looked up.
    Asked first, of every KiCad or standard land wherever it came from: the listing's own words against it
    (stdparts.not_plain_land: formed leads, more leads beside the tab than the land has). A land built from
    a read is asked by listing_clash, which sees its pads."""
    from . import package_text as PX, stdparts as SP
    row = row or {}
    fp, sym = st.get("footprint") or {}, st.get("symbol") or {}
    src = str(fp.get("source") or "")
    mpn = str(_par(item).get("Manufacturer Part Number") or "").strip()
    nameless = _no_part_number(mpn, item, ln, st.get("kind") or kind)
    if not fp or not sym or st.get("no_bom_part") or not src.startswith(("kicad:", "standard:", "datasheet:")) or nameless and (
            not unnumbered or src.startswith("kicad:Connector") or str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1] in ("Resistors", "Capacitors", "Inductors")):
        return None
    read = src.startswith("datasheet:")
    shape = st.get("read_package") if read else None           # the package the read this land is drawn from found
    # a maker's land that took a standard land's place is still the package the standard land was chosen for
    built = str((st.get("maker_land_from") or {}).get("source") or "" if read else src).split(":")[-1]
    said = "" if read or row.get("src_several") or easyeda_case(row) else str(row.get("src_package_said") or "")
    form, who = SP.not_plain_land(said, built) if said else None, ""         # (audit REL-13: a TO-92 with formed leads on the
    if not form and not read and built.startswith("TO-92") and "Wide" not in built:     # straight one's land)
        who, said = next(iter(_formed_words(item, ln, row)), ("", ""))       # the case alone may not say it, the words beside do
        form = "formed leads" if said else None
    if form and not any(repr(said[:60]) in str(v) for v in st.get("verify") or []):     # (else package_clash quotes it)
        return _not_built(st, item, f"{form} ({said[:80]!r})", who)
    diode = kind in ("D", "LED") or built.startswith("D_")
    dk = "D" if diode else kind
    hint, guess = str(st.get("hint_fp") or "").split(":")[-1].strip(), replaced_guess(st)
    other = str(hint_by(st).get("says") or "") if hint and hint == built and not guess else ""       # (says_other_package)
    if not read or built:
        if st.get("kicad_pair") and not other or any("its maker's own land, no look needed" in str(t) for t in st.get("tried") or []):
            return None
        if st.get("bridge_case_read") and (SP.bridge_case_of(built) or ("",))[0] == st["bridge_case_read"]:
            return None                            # a bridge case the datasheet's own words name, its body KiCad's for
            #                                        the case (put_datasheet: stdparts.bridge_rescue): not the BOM's alone
        if hint and hint == built and not guess and not other and str(sym.get("source") or "").startswith(("kicad:", "local:")):
            return None                            # the symbol for this part (KiCad's, or the user's own library's)
                                                   # names the same land in its Footprint property
        if src.startswith("kicad:") and (land_named_after(src[len("kicad:"):], mpn, kind, search_case(row)) or
                                         _land_of_number(src[len("kicad:"):], mpn)):
            return None                            # the land the BOM names is KiCad's land for this very part number
        if (_listing_says_which(row, built, other, diode, dk) if other else _search_confirms(row, built, diode, dk)) or \
                _mpn_names_package(st, item, ln, row, built, diode, dk, other):
            return None
        # a listing whose two cells give the outline together ('16-VFQFN Exposed Pad' and '16-VQFN (3x3)'): the pins, the
        # body and that there is a pad, but not the pad's size, which only the read of the datasheet can say: its own
        # numbers must name this very land (st["read_land"])
        if not other and case_fits_land(search_case(row), str(row.get("src_package_device") or ""), built, SP.kicad_names()) and \
                not _search_refuses(row, built) and ("EP" not in built or _one_land(st.get("read_land"), built)):
            return None
    said_read = _read_confirms(row, item, ln, mpn, shape) if shape else None
    if said_read or any(str(v).startswith("footprint") for v in st.get("verify") or []):
        return None                                # (or already held for its land)
    if other:
        if _list_names_land(ln, str(st["hint_fp"]).strip(), kind, diode, other) or \
                pdf and said_read is not False and other not in _TWO_MAKERS and _datasheet_confirms(st, item, row, mpn, built, diode, dk, pdf, shape):
            return None
        return (f"package: KiCad's symbol {hint_symbol(st).partition(':')[2]} names the footprint {built}, but its own description names {other}, and "
                f"nothing else says which of the two {mpn} comes in (land built: {src}): check which package the part has")
    said = _bom_package_text(item, ln, diode, dk)
    if read and said and _names_part_only(ln.get("footprint") or (item.get("footprint") or {}).get("kicad"), mpn):
        said = _bom_package_text(dict(item, footprint={}), dict(ln, footprint=None), diode, dk)
    if read and not said:                          # words the read was told of, that no table land is named by ('BGA-209')
        said = next((f"description {t!r}" for t in [description_package(item, ln, "")] if t), "")
    lost = not (said or pair) and guess and hint and hint == built      # (it came with a near match that is not the part's symbol any more; pair:
    #                                                                      asked about already, as another land than the picked symbol's)
    if not said and not lost:                      # the BOM names no package: the land is not the BOM's word
        return None
    if pdf and said_read is not False and _datasheet_confirms(st, item, row, mpn, built, diode, dk, pdf, shape):
        return None
    what = mpn if not nameless else str(ln.get("value") or "").strip() or f"the part at {str(ln.get('designator') or '?')[:40]}"
    head = f"package: only this BOM says which package {what} has (its {said}; land built: {src}) and "
    by_hand = "compare the land with the datasheet and release the part yourself"
    if lost:
        return (f"package: the land built ({src}) is the one of {guess['symbol'].split(':', 1)[1]}, a near match of {what} that somebody replaced by "
                f"another symbol, and nothing else says which package {what} has: pick its footprint too, or {by_hand}")
    if nameless:
        return head + f"the BOM line has no part number to look it up by: fill in the part number, or {by_hand}"
    listed = next((str(row.get(k)).strip()[:60] for k in ("src_package", "src_package_device", "src_description")
                   if str(row.get(k) or "").strip()), "")
    if str(row.get("status") or "").startswith("dnp"):
        return head + f"a do-not-populate line is not looked up in any part search: {by_hand}"
    if row.get("src_several"):
        return head + f"the part search lists this number under several makers, so no listing is this part's: {by_hand}"
    if listed:
        return head + f"the part search's listing does not name this package ({listed!r}): {by_hand}, or fix the BOM line"
    if no_listing(row, mpn):
        return head + f"the part search found no listing of this part number: check the number, or {by_hand}"
    return (head + "no part search has confirmed it: add a free DigiKey or Mouser key (docs/part-lookup-keys.md) and "
            f"run again so ecadlib can confirm it, or {by_hand}")


def _datasheet_confirms(st, item, row, mpn, built, diode, kind, pdf, shape=None):
    """True when the text of the part's own datasheet says it comes in the package of the land built (package_text): a KiCad
    land by its name, size, pitch and pad (package_text.land_shape), a land drawn from the datasheet read as the package that
    read found (shape: package_text.read_shape, which has no say about a KiCad land). A KiCad land is not asked about on a
    do-not-populate line (never looked up), a number several makers list (the sheet may be another's) or a part whose listing
    names a package: that one is not the land's (_search_confirms), so two sources disagree. A land the read built comes from
    this very sheet. What the PDF said is noted either way; a PDF that cannot be had or read confirms nothing."""
    from . import ds_route as DR, package_text as PX
    if not str((st.get("footprint") or {}).get("source") or "").startswith("datasheet:"):
        shape = None if str(row.get("status") or "").startswith("dnp") or row.get("src_several") or \
            any(_names_package(row.get(k), diode, kind) for k in ("src_package", "src_package_device", "src_package_said",
                                                                  "src_description")) else PX.land_shape(built)
    if not shape:
        return False
    try:
        data, link = pdf()
        if not data:
            return False
        folder = str(item.get("folder") or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        texts, whole = PX.page_texts(data)
        sheet = PX.Sheet(texts, mpn, diode or folder == "Diodes" or any(o.startswith("D_") for o in shape["own"]))
        three = diode or kind == "Q" or folder in ("Diodes", "Transistors")
        ok, why = PX.verdict(sheet, shape, whole, three)
        if not ok and (facts := DR.ordering_facts(texts, mpn, data)):       # (its table cells: slower, so asked last)
            ok, why = PX.verdict(sheet, shape, whole, three, facts)
    except Exception as e:                       # noqa: BLE001 -- no confirmation: the part stays held
        ok, why, link = False, f"it could not be read ({type(e).__name__})", "the datasheet"
    st.setdefault("tried", []).append(f"package: {built or shape['name'] or 'the read package'} for {mpn} " +
                                      ("confirmed" if ok else "not confirmed") + f" by the datasheet's own text: {why}, in {link}")
    return ok


_SAME_OUTLINE = ({"SOT-23-6", "SC-74-6_1.55x2.9mm_P0.95mm"},)   # SC-74 / SOT-457: the SOT-23-6 outline and land


def _same_outline(a, b):
    return any(a in g and b in g for g in _SAME_OUTLINE)


def _an(word):
    """'a' or 'an' before a word or number as said aloud ('an 8-pin', 'an 11-pin', 'an inductor', 'a 16-pin')."""
    w = str(word).lower()
    return "an" if re.match(r"[aeio]|led\b|8|11(?!\d)|18(?!\d)", w) else "a"


_LAND_KIND = {"R": "Resistors", "C": "Capacitors", "CP": "Capacitors", "L": "Inductors",
              "RES": "Resistors", "CAP": "Capacitors", "IND": "Inductors"}
# KiCad's chip lands (R_0603_1608Metric), and the ways people name their own: C0402, CAP_0402, IPC-7351's CAPC1005X55N
_LAND_KIND_NAME = re.compile(r"(R|CP|C|L)_|(RES|CAP|IND|R|CP|C|L)[_-]?\d{4}(?!\d)|(RES|CAP|IND)C\d{4}X\d")


def land_kind_clash(st, item):
    """'footprint: ...' when a resistor, capacitor or inductor is built on another kind's chip land (a 100nF C15 whose
    BOM footprint is R_0402_1005Metric): the BOM line names two parts, so a person says which."""
    name = _named_land(st.get("footprint"))
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    m = _LAND_KIND_NAME.match(name)
    if not m or cat not in _LAND_KIND.values() or _LAND_KIND[m.group(m.lastindex)] == cat:
        return None
    return (f"footprint: the part is filed under {cat} but the land built is {name}, another kind's land: check "
            "which part the BOM line is")


def _lcsc_words(ln):
    """How a hold names the text the part search gave for the BOM line's own LCSC number (row["src_lcsc"])."""
    return f"part search description of the line's LCSC number {ln.get('lcsc')}"


def value_clash(item, ln, row):
    """'value: ...' when a resistor's, capacitor's or inductor's (ferrite bead's) Value names another value than the
    BOM's description or the part search's description names (Value 22uH on a 'FIXED IND 2.2UH' part, a 10 nF part
    number whose part search says 1000PF): one of the two is a slip, so a person says which. A description naming
    no value of the kind, or the Value among those it names, is no clash. A Value that is the part number itself names no
    value: the number's own code does, else the one its description names is compared with the part search's."""
    from . import mpn_decode as MD
    from .altium_export import description_values
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    if cat not in ("Resistors", "Capacitors", "Inductors"):
        return None
    value, says = str(_par(item).get("Value") or "").strip(), "Value"
    if value and T.norm_mpn(value) == T.norm_mpn(ln.get("mpn")):
        code = MD.decode(ln.get("mpn")) or {}
        if code.get("value") is not None and cat == ("Resistors" if code["kind"] == "R" else "Capacitors"):
            value, says = MD.value_text(code), f"the part number {str(ln['mpn']).strip()} is"
        else:
            value = next(iter(description_values(ln.get("described") or ln.get("description"), cat).values()), "")     # (described: of a line whose
            says = "the line's description says" if ln.get("described") else "the BOM description says"              # remark is asked)
    if not value:
        return None
    cats = (cat, "Resistors") if cat == "Inductors" else (cat,)        # a bead's value is its impedance
    have = None
    for c in cats:
        for raw in (value, value.lower(), value.replace(" ", ""), value.replace(" ", "").lower()):
            v = passive_value(raw, c)
            if v is not None:
                have = (c, v)
                break
        if have:
            break
    prefix = re.fullmatch(r"\d+(?:[.,]\d+)?\s*([kKM]|[pnuµμ])", value)
    if not have and prefix and cat in ("Resistors", "Capacitors") and \
            (prefix.group(1) in "kKM") == (cat == "Capacitors"):   # '10k' on a capacitor, '100n' on a resistor
        return (f"value: Value {value} is spelled with a {'resistance' if cat == 'Capacitors' else 'capacitance'} "
                f"prefix but the part is filed under {cat}: check which part the BOM line is")
    milli = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*m(?:R|r|[Oo]hms?|OHMS?)", value)
    if not have and milli and cat == "Resistors":     # a shunt's '20mR' / '200 mOhm' (built-wrong hunt 2026-12-06: a
        have = ("Resistors", float(milli.group(1).replace(",", ".")) / 1000)   # Value no reader took was never compared)
    readings, wide = [have[1]] if have else [], False
    if not have and cat != "Inductors":              # a bare '22' or '103', a capacitor's '0.1' or '104', '887 1%'
        readings, own = MD.value_reads(value, cat), MD.decode(ln.get("mpn"))
        if own and any(MD._near(r, own["value"]) for r in readings) and not (
                cat == "Resistors" and re.fullmatch(r"\d+(?:\.\d+)?", value)):
            return None                              # its own part number agrees: a number in the description is a
        have = (cat, readings[0]) if readings else None       # remark ('ICHG = 890/R = 1.0 A (590R -> 1.5 A)' on an 887 ohm)
        wide = not (cat == "Resistors" and re.fullmatch(r"\d+(?:\.\d+)?", value))
    if not have:
        return None
    for w, text in (("BOM description", ln.get("description")), (_lcsc_words(ln), row.get("src_lcsc")),
                    ("part search description", row.get("src_description"))):
        of_part = re.search(rf"(?i)(?<![a-z])(?:{_KIND_WORD[cat]}|shunt|mlcc|ceramic|{cat[0]})(?![a-z\d])", str(text or ""))
        if wide and not of_part:                     # an odd spelling is compared only with a text on the part itself,
            continue                                 # not with a remark ('was 100 k', 'instead of the 7 mOhm R5')
        said = {(c, float(v)) for (c, v) in description_values(text, cat, loose=bool(of_part or re.match(r"\s*\d", str(text or ""))))}
        same = [v for c, v in said if c == have[0]]
        if same and not any(abs(v - r) <= 1e-6 * max(abs(v), abs(r), 1e-15) for v in same for r in readings):
            return (f"value: {says} {value} but the {w} {str(text)[:60]!r} names another value: one of the two is a "
                    "slip; check which value the part is")
    return None


def rating_clash(item, ln, row, st=None):
    """'rating: ...' when the part search lists the part with a lower voltage, a wider tolerance, a lower dielectric or less
    power than the BOM line asks for (audit 2026-12-21, P2: 'CAP CER 10UF 6.3V X5R' on a line that says 50 V was released),
    or the line asks a chip resistor for more watts than its size is sold with ('10k 5W' on an 0603, audit 2026-12-22).
    What the part number's own code says is compared for every line in mpn_decode.fill_lines."""
    from . import mpn_decode as MD
    from . import stdparts as SP
    kind = {"Resistors": "R", "Capacitors": "C"}.get(str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1])
    if not kind:
        return None
    code, text = MD.decode(ln.get("mpn")) or {}, str(row.get("src_description") or "")
    listed, fields = MD.ratings_in(text, kind=kind), MD.ratings_in(row.get("src_ratings"), kind=kind)
    told = code if "the part is worse than the line asks for" in str(ln.get("bom_hold") or "") else {}   # held by its code
    parts = [({k: fields[k] or listed[k] for k in listed if not code.get(k)}, text[:60] or row.get("src_ratings")),
             ({k: v for k, v in MD.ratings_in(row.get("src_lcsc"), kind=kind).items() if v != told.get(k)}, f"LCSC {ln.get('lcsc')}: {str(row.get('src_lcsc') or '')[:60]}")]
    ohms = passive_value(str(ln.get("value") or "").split(" ")[0], "Resistors") if kind == "R" else None
    for part, words in parts:
        if ohms == 0:
            part["tol"] = part["watts"] = None           # a jumper has no tolerance
        worse = MD.worse_than_line(ln, part, kind, f"the part search's part ({words})")
        if worse:
            return f"rating: {worse}"
    size = SP.chip_size(_named_land((st or {}).get("footprint")), strict=True) if ohms else None
    if size in MD.CHIP_WATTS and not MD.chip_watts(ln.get("mpn"), code):
        number = str(_par(item).get("Manufacturer Part Number") or "").strip()
        best = MD.CHIP_WATTS[size][2 if ohms < 1 or number else 1]           # (a number can be a special series')
        worse = MD.worse_than_line(ln, {"watts": best}, kind, f"the best chip resistor of its size {size}")
        if worse:
            return f"rating: {worse}"
    return None


_KIND_WORD = {"Resistors": r"resistors?|\bRES\b", "Capacitors": r"capacitors?|\bCAP\b",
              "Inductors": r"inductors?|\bIND\b|ferrite|bead"}


def kind_clash(item, ln, row=None):
    """'part kind: ...' when the BOM description, or the listing of the line's own LCSC number, calls the part a
    resistor, capacitor or inductor and the line was filed (by designator, value or part number) as another of the
    three ('Capacitor 10k' on R20): the line names two parts, so a person says which. A text naming two kinds names
    neither."""
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    if cat not in _KIND_WORD:
        return None
    for w, desc in (("BOM description", ln.get("description")), (_lcsc_words(ln), (row or {}).get("src_lcsc"))):
        said = [k for k, rx in _KIND_WORD.items() if re.search(rf"(?i)(?<![A-Za-z])(?:{rx})(?![A-Za-z])", english(str(desc or "")))]
        if len(said) == 1 and said[0] != cat:
            return (f"part kind: filed under {cat} but the {w} {str(desc)[:60]!r} names "
                    f"{_an(said[0])} {said[0][:-1].lower()}: "
                    "check which part the BOM line is")
    return None


# part kinds as a part search's listing prints them (DigiKey's short codes, Mouser's and LCSC's category names). Read in
# a listing only: a BOM's own description may say what the part is for ('LED current limit' on R5)
LISTED_KIND = {k: re.compile(rf"(?i)(?<![A-Za-z])(?:{rx})(?![A-Za-z])") for k, rx in (
    ("resistor", r"resistors?|(?<!ceramic )RES"), ("capacitor", r"capacitors?|CAP"),
    ("inductor", r"inductors?|IND|ferrites?|beads?"), ("LED", r"LEDs?|light[ -]emitting|emitters?"),
    ("diode", r"diodes?|rectifiers?|zener|TVS|ESD|suppressors?|s(?:c?hott?k|chott)\w*"),
    ("fuse", r"fuses?|poly ?fuses?|resettable|PTC[ -]+res\w+"), ("varistor", r"varistors?|MOVs?"),
    ("thermistor", r"thermistors?|NTC|therm(?= [NP]TC)"), ("potentiometer", r"trimmers?|potentiometers?|pot(?= \d)"),
    ("crystal", r"crystals?|xtals?(?! osc)|resonators?|ceramic res"), ("oscillator", r"oscillators?|osc"),
    ("common-mode choke", r"common[ -]mode|CMC"), ("filter", r"filters?"), ("transformer", r"transformers?|xfmr|balun"),
    ("transistor", r"transistors?|mosfets?|trans(?= (?:NPN|PNP))"), ("gas discharge tube", r"gas discharge|GDTs?"),
    ("light sensor", r"photo[ -]?(?:diodes?|transistors?|sensors?)|sensor (?:opt|photo)\w*"),
    ("radio part", r"attenuators?|couplers?|diplexers?|splitters?|antennas?|RF ANT"), ("test point", r"test ?points?"))}
DRAWN_KIND = {"R": "resistor", "R_US": "resistor", "C": "capacitor", "C_Polarized": "capacitor", "L": "inductor",
              "FerriteBead": "inductor", "LED": "LED", "Fuse": "fuse", "Polyfuse": "fuse", "Varistor": "varistor",
              "Thermistor_NTC": "thermistor", "Thermistor_PTC": "thermistor", "Crystal": "crystal",
              **dict.fromkeys(("D", "D_Schottky", "D_Zener", "D_TVS", "D_TVS_Bidirectional"), "diode")}


def symbol_clash(st, row, ln=None):
    """'part kind: ...' when the part got a generic symbol (a resistor's, a coil's, a diode's ...) and the part search's
    listing of this part number names another kind and not that one ('VARISTOR 25V 120A 0805' on L3, drawn as a coil), or
    the listing or the BOM description another member of the symbol's family (a Zener drawn for a 'DIODE STANDARD', also
    when the BOM line was corrected after the part was built): the pads may fit, but the schematic would show another part."""
    from . import stdparts as SP
    src = str((st.get("symbol") or {}).get("source") or "").split(":")
    drawn = DRAWN_KIND.get(src[-1]) if src[:-1] in (["standard"], ["kicad", "Device"]) else None
    if not drawn:
        return None
    text = str((row or {}).get("src_description") or "")
    for where, t in (("part search description", text), (_lcsc_words(ln or {}), str((row or {}).get("src_lcsc") or ""))):
        said = [k for k, rx in LISTED_KIND.items() if rx.search(t)]
        if said and drawn not in said:
            return (f"part kind: the symbol drawn is {_an(drawn)} {drawn}'s but the {where} {t[:60]!r} names "
                    f"{_an(said[0])} {said[0]}: check which part the BOM line is")
    for where, t in (("part search description", text), ("BOM description", str((ln or {}).get("description") or ""))):
        shows = SP.symbol_differs(src[-1], english(t))
        if shows:
            return (f"part kind: the symbol drawn is {_an(shows[0])} {shows[0]}'s but the {where} {t[:60]!r} names "
                    f"{_an(shows[1])} {shows[1]}: check which part the BOM line is")
    return None


def _own_values(ln):
    """The ohms, farads or henries of a line's part, by its number and its Value cell."""
    from .altium_export import description_values
    from .mpn_decode import decode
    got = (decode(_number_of(ln)) or {}).get("value")
    cell = [v for cat in ("Resistors", "Capacitors", "Inductors") for c, v in description_values(str(ln.get("value") or ""), cat, loose=True) if c == cat]
    return {float(v) for v in (*cell, *([f"{got:.6g}"] if isinstance(got, float) else []))}


def called_clash(st, ln, before=()):
    """'part kind: ...' when a cell of the line is nothing but the name of another kind of part than the general symbol drawn shows ('varistor'
    beside a resistor: part_kinds.not_a). before: what the other checks said of this line, one of which may have named the two already."""
    from . import other_part, part_kinds as PK
    from .altium_export import description_values
    source = str((st.get("symbol") or {}).get("source") or "")
    src = source.split(":")
    if any(str(c or "").startswith("part kind: ") for c in before):
        return None
    if not re.match(r"standard:|kicad:(?:Device|Switch|Connector\w*):", source):             # (KiCad's own chip: '100nF 50V' is another row's)
        cell, other = next(((c, k) for c in PK.what_cells(ln, kinds=True) if (k := other_part.in_anothers_unit(source, c))), ("", ""))
        return f"part kind: the symbol drawn is KiCad's {src[-1]} but the {'BOM description' if cell == str(ln.get('description') or '') else 'BOM line'} {cell[:60]!r} names " \
               f"{_an(other)} {other}: check which part the BOM line is" if other else None
    own = _own_values(ln)
    told = re.match("(?:R|R_US|C|C_Polarized|L|FerriteBead)$", src[-1]) and other_part.in_anothers_unit(source, ln.get("value"))      # (by the check of its Value)
    henry = lambda t: any(c == "Inductors" for c, _ in description_values(t, "Inductors")) and not description_values(t, "Resistors")
    for said in PK.what_cells(ln, kinds=True):
        where = "BOM description" if said == str(ln.get("description") or "") else "BOM line's"
        if src[-1] == "FerriteBead" and henry(said):                                   # (a bead is bought by its ohms at 100 MHz)
            return f"part kind: the symbol drawn is a ferrite bead's but the {where} {said[:60]!r} is an inductance: check which part the BOM line is"
        if other := (not PK.circuit(said) and (PK.not_a(src[-1], said) or _number_of(ln) and other_part.of_another(source, said, own))
                     or not told and other_part.in_anothers_unit(source, said)):
            return (f"part kind: the symbol drawn is {'a switch' if src[1] == 'Switch' else PK.shows(src[-1]) or 'a connector'}'s but the {where} {said[:60]!r} names "
                    f"{_an(other)} {other}: check which part the BOM line is")
    return None


_LED_COLOUR = re.compile(r"(?i)(?<![A-Za-z])(?<!rohs )(?<!rohs/)(?<!free )(red|green|blue|white|yellow|amber|orange|infrared|IR)(?![A-Za-z])"
                         r"(?! (?:compound|product|partner|package))")
# the voltages a text gives ('3V3', '5.1V', '5VWM')
_VOLT = re.compile(r"(?<![A-Za-z0-9.,])(\d+(?:[.,]\d+)?) ?[Vv](?:(\d{1,2})(?!\d))?")
_OUT_VOLT = re.compile(rf"(?i)\bREG(?:ULATOR)? (?:[A-Z]+ ){{0,3}}(?P<a>{_VOLT.pattern})|(?P<b>{_VOLT.pattern})[ ,]{{0,2}}(?:fixed(?! LDO)|out(?:put)?)\b|"
                       rf"\b(?:fixed|output)(?: (?:output|voltage|positive|negative|of))*,? (?P<c>{_VOLT.pattern})")


_BY_VOLT = re.compile(r"(?i)(?<![A-Za-z])(?:LDO|reg\w*|zener|TVS|relay|VREF|diode)(?![A-Za-z])|(?<![A-Za-z0-9.,])\d+(?:[.,]\d+)? ?(?:m?[AW]|%)(?![A-Za-z])")
#                                 what a Value cell has beside its one voltage: 'Zener5.1V', 'ZENER_3V3', 'TVS 5V', '3.3V 500mW'


def _volts_of(text):
    return {float(a.replace(",", ".")) if not b else float(f"{re.split('[.,]', a)[0]}.{b}") for a, b in _VOLT.findall(str(text or ""))}


# a fuse's amperes, a crystal's hertz: the Value is one number of that unit and nothing else ('500mA', '16 MHz')
_ONE_NUMBER = {u: re.compile(rf"(?<![A-Za-z0-9.,/])(\d+(?:[.,]\d+)?) ?([{p}]?){u}(?![A-Za-z0-9])", re.I) for u, p in (("A", "mu\u00b5"), ("Hz", "kM"))}


def _numbers_of(unit, text):
    scale = {"m": 1e-3, "u": 1e-6, "\u00b5": 1e-6} if unit == "A" else {"k": 1e3, "m": 1e6}
    return [float(n.replace(",", ".")) * scale.get(p.lower(), 1) for n, p in _ONE_NUMBER[unit].findall(str(text or ""))]


@functools.lru_cache(maxsize=1)
def _kicad_parts():
    """{a part number as KiCad names its symbol, normalised: its libraries}, from the index shipped with ecadlib: what tells a
    USB bridge from a regulator in a BOM's words. A name with x's stands under what is before the first one."""
    out = {}
    try:
        names = json.loads(gzip.decompress(KiCadLibrary.SNAPSHOT.read_bytes()).decode("utf-8"))["symbols"]
    except (OSError, ValueError, KeyError, EOFError):
        return out
    for name, libs in names.items():
        libs = {b for b in libs if not re.match(r"Connector|Device$|power$|Graphic|Mechanical|Simulation|Jumper|Switch$", b)}
        key = norm_mpn(re.split(r"(?<=.{4})x", name)[0])
        if libs and len(key) >= 4 and re.search(r"\d", key) and not re.fullmatch(r"PT\d{3,4}", key):          # (PT100: a kind of sensor)
            out.setdefault(key, set()).update(libs)
    return out


def _kicad_kind(number):
    """({KiCad's names for a part number, or for the parts a shorter name stands for}, {their libraries}): FT232RL -> ({FT232RL},
    {Interface_USB}), BSS138LT1G -> ({BSS138}, {Transistor_FET}). A common transistor or regulator KiCad has no symbol for is one of its
    family (stdparts.FAMILY: SI2302). Two empty sets when neither knows it."""
    from . import stdparts as SP
    parts, n = _kicad_parts(), norm_mpn(re.sub(r"(?i)^(?:SN|MC|CD|HEF|NLV)(?=74[A-Z]{1,5}\d)", "", str(number)))
    cut = next((n[:k] for k in range(len(n), 3, -1) if n[:k] in parts and not n[k - 1:k + 1].isdigit() or n[:k] in parts and k == len(n)), None)
    names = {cut} if cut else {p for p in parts if len(n) >= 4 and p.startswith(n) and not (n[-1] + p[len(n)]).isdigit()}
    libs = set().union(*(parts[p] for p in names)) if names else set()
    kind = next((what[0] for rx, _, what in SP.FAMILY if re.match(rx, n)), "")
    return names or {n} if kind else names, libs | {"regulator" if kind == "REG" else "transistor"} if kind else libs


# what a description says of another part it does not mean: that this one replaces it, is like it, works for it
_BESIDE = re.compile(r"(?i)replac|instead|compat|equiv|alternat|similar|sibling|substitut|complement|second source|identical|interchang|drop-?in|clone|"
                     r"\b(?:like|or|vs|was|old|ex|not)\b")
_BEFORE = re.compile(r"(?i)\b(?:for|with|and|to|of|than|from|by|on|at|via|the)$|[+&/]$")


def _one_makers(a, b):
    """True for two types of one maker that KiCad knows and a letter tells apart: TXB0108 / TXS0108E, TL431 / TLV431, IRF540 / IRL540. Other letters
    are as often another maker's (NE555 / LM555)."""
    a, b = (re.match(r"([A-Z]+)(\d+)", norm_mpn(t)) for t in (a, b))
    if not a or not b or a[2] != b[2]:
        return False
    x, y = sorted((a[1], b[1]), key=len)
    one = len(x) == len(y) > 2 and x[0] == y[0] and sum(p != q for p, q in zip(x, y)) == 1 or len(y) == len(x) + 1 > 2 and y[:len(x)] == x
    (names, _), (own, _) = _kicad_kind(a.string), _kicad_kind(b.string)
    return bool(one and names and own and not names & own)


def other_part_clash(st, ln):
    """'part number: ...' when the BOM line's description names another part than its number and that is one of the same kind: an
    FT232RL beside a CH340G, a BSS138 beside a 2N7002 (review 2026-12-23: with the number read from the Value nothing else on the
    line says which part it is). The same kind: KiCad has both in one library, or they are two types of one maker's series
    (LM358 / LM393). A description often names a part this one belongs to, replaces or is like ('TMC2209 VS bulk', 'LDO for
    ESP32-S3', 'Replaces AMS1117-3.3', another maker's number of the same type: LM555 / NE555), and KiCad's own text on the
    symbol may name another: no clash. One that says nothing else but the kind of part ('GD32F103C8T6 MCU') names the line's own part,
    whatever that is (part_kinds.names_only). On 5,876 lines of 589 real lists it holds none that is right."""
    from . import mpn_decode as MD, part_kinds as PK
    mpn, desc = (str((ln or {}).get(k) or "").strip() for k in ("mpn", "description"))
    words = [w.strip(".:'\"") for w in re.split(r"[\s,;()\[\]]+", desc)]
    if not mpn or not desc or not MD._part_code(mpn) or _BESIDE.search(desc):
        return None
    kicads = " ".join(str(t) for t, src in ((st.get("found") or {}).get(k) or ("", "") for k in ("description", "kicad_description")) if str(src).startswith("KiCad symbol "))
    only = PK.names_only(desc)
    for i, w in enumerate(words[:10]):
        if not MD._part_code(w) or not MD._apart(w, mpn) or w in kicads or _BEFORE.search(" ".join(words[:i])):
            continue
        sister = _one_makers(w, mpn)
        if not sister and MD.part_relation(w, mpn) in ("same", "similar"):
            continue
        a, b = (re.match(r"([A-Z]+)(\d{2,})(?!\d|[A-Z]+\d{2})", t.upper()) for t in (w, mpn))
        if a and b and a[2] == b[2] and a[1] != b[1] and not sister:
            continue                                                   # another maker's number of the same type (not 25LC256 / 24LC256, GD32F103 / STM32F103)
        a, b = (re.match(r"(\d{0,2}[A-Z]+?)(\d{2}(?=[A-Z]+\d{2}))?[A-Z]*(\d{2,})", re.sub(r"^SN(?=74)", "", t.upper())) for t in (w, mpn))
        (names, libs), (own, ours) = _kicad_kind(w), _kicad_kind(mpn)
        series = a and b and a[1] == b[1] and len(a[3]) == len(b[3]) >= 3 and MD._two_types(w, mpn) == "two"
        if w == only and not (sister or series or libs & ours) and PK.works_with(desc, libs):
            continue
        if w == only or sister or series or libs & ours and not names & own:
            return (f"part number: the BOM line's description {desc[:60]!r} names {w}, another part than its number {mpn}: check which of the "
                    "two the line is, then fix the BOM line")
    return None


def words_clash(st, item, ln, row):
    """'part kind: ...' when the BOM line and the part its number names say opposite things: a PNP beside an MMBT3904, a
    P-channel beside an AO3400A, a GREEN beside a red LED, a Value of 3V3 beside a 1.8 V regulator (second reader,
    2026-12-22). What the part is: the part search's text, the text of the line's own LCSC number, the KiCad symbol of
    this very number. A cell or a text that names both of a pair settles nothing (part_kinds.apart). The name of the symbol the
    line was drawn with is read as well: Q_NPN_BEC beside a 2N7002, D_Zener beside a 1N4148W."""
    from . import mpn_decode as MD, part_kinds as PK
    value, cells = str(ln.get("value") or "").strip(), PK.what_cells(ln)
    alone = re.sub(r"[_+/;±]|,(?!\d)", " ", _BY_VOLT.sub(" ", value)).strip()      # ('5,1V': a decimal comma)
    asked = _volts_of(alone) if re.fullmatch(rf"{_VOLT.pattern}(?: ?DC)?", alone) else set()
    if asked & {float(f"{a}.{b or 0}") for a, b in re.findall(r"(\d+)V(\d?)", str(ln.get("mpn") or "").upper())}:
        asked = set()                              # the part number itself says it: MMBZ12VAL is a 12 V TVS of 8.5 V standoff
    texts, by = [("part search description", (row or {}).get("src_description")), (_lcsc_words(ln), (row or {}).get("src_lcsc"))], _kicad_facts(st)
    kicads = [(f"text of {src}", t) for t, src in ((st.get("found") or {}).get(k) or ("", "") for k in ("description", "kicad_description"))
              if str(src).startswith("KiCad symbol ")]
    texts += kicads or ([(f"text of KiCad symbol {by['symbol']}", by["facts"].split(" ; ")[1])] if by else [])     # (a finished part, asked again)
    for where, text in ((w, str(t)) for w, t in texts if t):
        known = by["facts"] if by and where.startswith("text of KiCad symbol") else text                    # (with KiCad's keywords)
        for pair in filter(None, (PK.apart(said, known) for said in cells)):
            return f"part kind: the BOM line says {pair[0]} but the {where} {text[:60]!r} says {pair[1]}: check the part number"
        for more in filter(None, (PK.asks_more(said, known) for said in cells)):
            return f"rating: the BOM line asks for {more[0]} but the {where} {text[:60]!r} says {more[1]}: the part is worse than the line asks for; fix the BOM line"
        for said in cells if LISTED_KIND["LED"].search(text) else ():
            a, b = ({{"amber": "yellow", "orange": "yellow", "ir": "infrared"}.get(c.lower(), c.lower()) for c in _LED_COLOUR.findall(t)} for t in (said, text))
            if a and b and not a & b:
                return (f"part kind: the BOM line says {'/'.join(sorted(a))} but the {where} {text[:60]!r} says "
                        f"{'/'.join(sorted(b))}: check the part number")
        for unit in _ONE_NUMBER:
            own, listed = _numbers_of(unit, value) if _ONE_NUMBER[unit].fullmatch(value) else [], _numbers_of(unit, text)
            if own and listed and not any(abs(own[0] - v) <= 0.01 * max(own[0], v) for v in listed):
                return f"part kind: the BOM's value is {value} but the {where} {text[:60]!r} names another: check the part number"
        own = MD.fixed_output(_number_of(ln), known)
        for v in (MD.other_output(PK.plain(said), own) for said in cells if said != value) if not MD.fixed_output(_number_of(ln)) else ():
            if v is not None:                                          # (a voltage the number itself says: mpn_decode.words_clash)
                return (f"part kind: the BOM line says {v:g} V out but the {where} {text[:60]!r} says {', '.join(f'{o:g} V' for o in sorted(own))}: "
                        "check the part number")
        if asked:
            volts, (under, over) = own or _own_volts(text), (0, 0.03)
            if re.search(r"(?i)\bTVS\b|suppress|transil", text):       # a TVS by its breakdown voltage, or by the rail it is on
                under, over = 0.1, 0.3
            if volts and not any(abs(v - w) <= 0.03 * w for v in asked for w in volts) \
                    and not any((1 - under) * min(volts) <= v <= (1 + over) * min(volts) for v in asked):
                return (f"part kind: the BOM's value is {value} but the {where} {text[:60]!r} says "
                        f"{', '.join(f'{v:g} V' for v in sorted(volts))}: check the part number")
    return None


def _colours(text):
    return {{"amber": "yellow", "orange": "yellow", "ir": "infrared"}.get(c.lower(), c.lower()) for c in _LED_COLOUR.findall(str(text or "").replace("_", " "))}


def _hertz(text):                                                                        # ('12M' of a crystal is 12 MHz; the 7M of '7M-16.000MEEQ-T' is TXC's)
    return set(_numbers_of("Hz", re.sub(r"(?<=\d) ?M(?![\w-])", "MHz", str(text or ""))))


# what an LED, a fuse and a crystal are bought by: how a cell states it, how far two spellings of one may be apart, and how a hold writes it
_BOUGHT_BY = {"an LED": (_colours, 0, str), "a fuse": (lambda text: set(_numbers_of("A", text)), 0.03, lambda a: f"{a:g} A"),
              "a crystal": (_hertz, 0.002, lambda f: f"{f / 1e6:g} MHz" if f >= 1e6 else f"{f / 1e3:g} kHz")}


def figure_clash(st, ln):
    """'part kind: ...' when two cells of the line, or one of them and the part number's own code, state another colour of an LED, another current of
    a fuse or another frequency of a crystal: 'green' beside 150060RS75000, '5 A' beside 0466003.NR, '16 MHz' beside ABLS-12.000MHZ. A cell that
    names several (hold and trip current) fits when one of them does. On 460 such lines of real lists it holds none."""
    from . import mpn_decode as MD, part_kinds as PK, stdparts as SP
    source = str((st.get("symbol") or {}).get("source") or "")
    kind = PK.shows(source) if re.match(r"standard:|kicad:(?:Device|LED):", source) else ""
    if kind not in _BOUGHT_BY:
        return None
    read, apart, written = _BOUGHT_BY[kind]
    same = lambda a, b: any(x == y or apart and abs(x - y) <= (0.03 if kind == "a crystal" and min(x, y) < 1e5 else apart) * max(x, y) for x in a for y in b)
    show = lambda found: "/".join(sorted(map(written, found)))
    own, before = MD.stated(_number_of(ln), kind), []
    if kind == "a fuse" and MD.ONE_TIME_FUSE.match(_number_of(ln)) and (said := next((c for c in PK.what_cells(ln) if SP.PTC.search(c)), None)):
        return f"part kind: the BOM line's {said[:60]!r} names a resettable fuse but its part number {_number_of(ln)} is one that blows: check the part number"
    own = set().union(*map(_colours, own)) if kind == "an LED" else own
    for cell in (*PK.what_cells(ln), str(ln.get("described") or "")):
        found = read(cell)
        if found and own and not same(found, own):
            return f"part kind: the BOM line says {show(found)} but its part number {_number_of(ln)} is one of {show(own)}: check the part number"
        if other := next((f for f in before if found and not same(found, f)), None):
            return f"part kind: the BOM line says {show(other)} and {show(found)}: check which of the two the part is"
        before += [found] if found else []
    return None


def lcsc_clash(item, ln, row):
    """'LCSC C7950 is LM358DR, not 2N7002 ...' when the BOM line's own LCSC number is another part's. A resistor, capacitor
    or inductor whose value is known is compared by value, size and rating (value_clash ...): another maker's equivalent
    is normal there."""
    from . import mpn_decode as MD
    passive = _passive(item) in _KIND_WORD
    how = MD.listing_differs(ln, row.get("src_lcsc_mpn"), row.get("src_lcsc_package"))
    if passive and _par(item).get("Value"):
        return _lcsc_is(ln, row["src_lcsc_mpn"]) if (how or row.get("src_lcsc_mpn") and not ln.get("mpn")) \
            and _no_such_part(item, ln, row) else None
    return _lcsc_is(ln, row["src_lcsc_mpn"]) if how == "other" or how and passive else None


def _no_such_part(item, ln, row):
    """The listing of a resistor's, capacitor's or inductor's LCSC number is no such part, so no value there was compared:
    its text names no resistor, capacitor or inductor and gives no value of one (an op amp's, a pin header's), or it is a
    ferrite bead's on a coil's line or a coil's on a bead's. A listing with no text says nothing."""
    from . import mpn_decode as MD
    from .altium_export import description_values
    text, cat, listed = str(row.get("src_lcsc") or ""), _passive(item), str(row.get("src_lcsc_mpn") or "")
    for own in (listed, str(row.get("src_lcsc_package") or "")):
        text = text.replace(own, " ") if own else text
    if not re.search(r"\w", text):
        return False
    henry, bead = any(c == "Inductors" for c, _ in description_values(text, "Inductors")), re.search(r"(?i)ferrite|(?<![a-z])beads?(?![a-z])", text)
    if cat == "Inductors" and (henry or bead):
        return henry and not bead if Run.ferrite(item, ln) else not henry
    return not (re.search(r"(?i)resist|capacit|induct|choke|mlcc|shunt|ceramic", text) or description_values(text, cat)
                or MD.decode(listed) or any(rx.search(text) for rx in LISTED_KIND.values()))     # (another kind by its word: symbol_clash)


def _passive(item):
    return str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]


def _lcsc_is(ln, listed):
    return f"LCSC {ln.get('lcsc')} is {listed}, not {ln.get('mpn') or ln.get('value')}: fix the BOM's LCSC number"


def _names_maker(text):
    """A maker cell that names one: not empty, not a stand-in ('Generic', 'any')."""
    return RC._filled(text) and not re.fullmatch(r"(?i)generic|any|various|multiple|unknown|(?:any|other) (?:maker|vendor)s?|"
                                                 r"equivalent|equiv\.?", str(text).strip())


def maker_clash(ln, row):
    """'maker: ...' when the BOM names a maker and the part search lists this exact part number only under other
    makers (an MCP2562 the BOM says is Microchip's, found only as Texas Instruments'): the part built may be another
    maker's part of the same number, so a person says which."""
    bom = str(ln.get("manufacturer") or "").strip()
    if not _names_maker(bom):
        return None

    from . import mpn_decode as MD, stdparts as SP
    mpn = str(ln.get("mpn") or "").strip()
    d = MD.decode(mpn) if mpn else None
    if d or (mpn and re.sub(r"[\s-]", "", bom).upper() == re.sub(r"[\s-]", "", mpn).upper()):
        words = d["series"].split(" ") if d else []
        coder = " ".join(words[:-1]) if len(words) > 1 else " ".join(words)   # 'Yageo RC/AC/..' -> Yageo
        shared = coder.split(" / ") if " / " in coder else []     # one code of two makers: each by the names it goes by (FH)
        if not d or not (P.same_maker(bom, coder) or any(SP.maker_is(c.lower(), bom) for c in shared)):     # a maker's own ordering code (RC0402FR-07..L is Yageo's), or
            return (f"maker: the BOM names {bom} but the part number {mpn} is "   # the part number typed as the maker
                    + (f"{coder}'s ({d['series']} code)" if d else "in the maker column too")
                    + ": check whose part it is")
    listed = [m.strip() for m in str(row.get("src_makers") or "").split(";") if m.strip()]
    listed += [m for m in [str(row.get("src_manufacturer") or "").strip()] if m and m not in listed]
    if any(P.same_maker(bom, m) for m in listed):
        return None
    if not listed:
        own = "" if d else MD.not_that_makers(mpn, bom)
        return f"maker: the BOM names {bom} but the part number {mpn} begins as only those of {own} do: check whose part it is" if own else None
    if {P.maker_key(bom)} | {P.maker_key(m) for m in listed} <= {"NXP", "NEXPERIA"}:
        return None                       # NXP's standard products (logic, discretes) are Nexperia's since 2017

    return (f"maker: the BOM names {bom} but the part search lists {_par_safe(listed)} for this part number: check "
            "whose part it is")


def _symbol_facts(sym_ref, props, mpn, row, *more):
    """What is known of a part by its KiCad symbol, as one text: the library, KiCad's description and keywords, the names, and the
    part search's own text for this very number (order_codes reads a line's words against it)."""
    listed = row.get("src_description") if norm_mpn(row.get("src_mpn") or "") == norm_mpn(mpn) else ""
    return " ; ".join(filter(None, (sym_ref.split(":")[0].replace("_", " "), props.get("Description"), props.get("ki_keywords"), mpn, *more, listed)))


def _kicad_facts(st):
    """st["order_code"], what is known of a part by its KiCad symbol, while that is the symbol it has; {} otherwise."""
    by = st.get("order_code") or {}
    return by if by and str((st.get("symbol") or {}).get("source") or "") == f"kicad:{by['symbol']}" else {}


def order_code_clash(st, ln, row):
    """'maker: ...' or 'part kind: ...' when its maker's letters after KiCad's name said what the part is (Run.order_code_agrees)
    and a line contradicts that: another maker, '5 Volt', 'dual' (order_codes.unknown_words). Nobody has looked at such a part,
    so each of its lines is asked, and asked again of a finished one. A part KiCad has by its whole name (code '') is held only by the
    words for another kind of part (order_codes.other_kind), its symbol's name among them (LED, Crystal)."""
    from . import order_codes as OC, part_kinds as PK
    from .bom_triage import admin_header, other_cells
    by, row = _kicad_facts(st), row or {}
    if not by:
        return None
    bom, listed = str(ln.get("manufacturer") or "").strip(), str(row.get("src_manufacturer") or "").strip()
    if by["code"] and _names_maker(bom) and not OC.made_by(by["maker"], bom):
        return (f"maker: the BOM names {bom} but the part number {by['mpn']} ends in {by['maker']}'s letters '{by['code']}': "
                "check whose part it is")
    if by["code"] and row.get("src_several"):
        return f"maker: the part search lists several makers for {by['mpn']} and the BOM names none: check whose part it is"
    if by["code"] and _names_maker(listed) and not OC.made_by(by["maker"], listed):
        return (f"maker: the part search lists {listed} for {by['mpn']} but its letters '{by['code']}' are {by['maker']}'s: "
                "check whose part it is")
    every = (str(ln.get("value") or "").replace("_", " "), ln.get("description"), *(f"{h}: {v}" for h, v in other_cells(ln).items() if not admin_header(h)))
    said = next(filter(None, (*(OC.unknown_words(cell, by["facts"]) for cell in every if by["code"]), *(OC.other_kind(cell, by["facts"]) for cell in PK.what_cells(ln, kinds=True)))), "")
    whole = f" ({by['mpn']} without '{by['code']}')" if by["code"] else ""
    return f"part kind: the BOM line says {said} but the text of KiCad symbol {by['symbol']}{whole} says nothing of it: check the part number" if said else None


def _number_of(ln):
    """The part number of a BOM line, '' for none or a word in its place ('DNP', 'N/A')."""
    mpn = str(ln.get("mpn") or "").strip()
    return "" if T.placeholder_mpn(mpn) else mpn


def designator_clash(st, ln):
    """'part kind: ...' when a designator of the line stands for another kind of part than its number: an LM393 on Q1, a BAT54S on C7 (part_kinds.other_letters)."""
    from . import mpn_decode as MD, part_kinds as PK
    by, mpn = _kicad_facts(st), _number_of(ln)
    libs = {by["symbol"].split(":")[0]} & set().union(*_kicad_parts().values()) if by else set()          # (a library of a later KiCad says nothing)
    if not by and re.search(r"[A-Za-z]", mpn) and re.search(r"\d", mpn):              # (a passive's letter gave the part a passive's symbol: 1N4148W on L7)
        names, kinds = _kicad_kind(mpn)
        if any(len(norm_mpn(mpn)) - len(n) < 5 for n in names):                       # (SS12D07VG6, a switch, is no SS12)
            libs = {{"transistor": "Transistor_FET", "regulator": "Regulator_Linear"}.get(k, k) for k in kinds}
    drawn = (st.get("symbol") or {}).get("source") or ""
    lib = PK.generic_library(drawn) if not libs else ""
    if lib == "Resistor" and (MD.decode(mpn) or {"value": passive_value(ln.get("value") or "", "Resistors")})["value"] == 0:
        lib = ""                                                                      # (a 0 ohm link stands in for whatever was drawn there)
    if lib:                                                                           # (a Schottky on the plain diode's symbol, on U3)
        libs = {lib}
    pair = any(k.startswith("Transistor") for k in libs) and bool(re.search(r"(?i)\b(?:dual|array|pair|half[- ]?bridge)\b", by.get("facts") or ""))
    where = str(ln.get("designator") or "")
    if lib in ("Resistor", "Capacitor"):                                              # (RL4 is a load resistor there, C_D1 a capacitor)
        where = " ".join(w for w in re.split(r"[\s,;]+", where) if not w.upper().startswith(lib[0]))
    guard = libs == {"Diode"} and re.search(r"(?i)TVS|(?<![a-z])ESD(?![a-z])|transient", f"{drawn} {by.get('facts') or ''}")
    other = PK.other_letters(where, {"Diode_TVS"} if guard else libs, pair)           # (a protection diode is at home on U too)
    known = f"the symbol built is {PK.shows(drawn)}'s" if lib else f"KiCad has the part number {mpn} in its library {'/'.join(sorted(libs))}"
    return f"part kind: the designator {other[0]} is {other[1]}'s but {known}: check which part the BOM line is" if other else None


def _drawn_names(ln):
    """The names of the schematic symbols a BOM line says it was drawn with (its LibRef, a 'Symbol' column), without their library."""
    from .bom_triage import line_cells
    names = (cell.split(":")[-1].strip() for role, _, cell in line_cells(ln) if role == "symbol")
    return list(dict.fromkeys(n for n in names if n and norm_mpn(n) != norm_mpn(ln.get("mpn") or "")))


def remark_clash(st, item, ln, row, kind):
    """The clash of a cell beside the description that says which part this is: one that tells to use another ('use BSS84', part_kinds.asks_for)
    or holds nothing but another part's number, a kind, a voltage or a package ('BAT54C', 'P-channel', '5V version', 'TSSOP': part_kinds.statement),
    which is read as if it were the description. So is a column of one figure ('Output Voltage: 5V', param_columns.says). What a longer remark
    says is as often of the circuit, an alternative or another board."""
    from . import mpn_decode as MD, param_columns as PC, part_kinds as PK, stdparts as SP
    from .bom_triage import _ALTERNATE_HEADER, _camel_header, _fold, line_cells
    mpn, silent = _number_of(ln), None

    def asked(text):
        x = dict(ln, description=text, described=ln.get("description"), other_cells="", libref="", mpn_cell="")
        own = [f"BOM line {ln.get('designator') or '?'}: {c}" for c in (MD.words_clash(x), MD.wiring_clash(x)) if c]
        return [c for c in (*_clashes(st, _as_line(item, x), x, row, kind, False), chip_size_clash(st, _as_line(item, x), x, row)) if c] + own

    def heard(text):
        nonlocal silent
        silent = asked("") if silent is None else silent
        return next((c for c in asked(text) if c not in silent), None)

    for role, head, cell in line_cells(ln) if mpn else ():
        title = _fold(_camel_header(head))
        figure, shown = PC.says(head, cell) if role in ("said", "admin") else "", repr(f"{head.strip()}: {cell.strip()}"[:60])
        if figure and (c := heard(figure)):                                    # ('Output Voltage: 5V')
            c = c.replace(repr(figure), shown)
            return re.sub(r"\b(BOM(?: line's)?|the) description", r"\1 column", c if shown in c else re.sub(r"(the BOM line says .+?) but ", lambda m: f"{m[1]} ({shown}) but ", c, count=1), count=1)
        if role not in ("said", "admin", "maker") or _ALTERNATE_HEADER.search(title):
            continue
        code, says = PK.asks_for(cell), PK.statement(cell, title)
        if not code and says and says[1] and not _NUMBER_TITLE.search(title) and (_kicad_kind(says[1])[0] or _same_tail(says[1], mpn) or
                                                                                  all(SP.TVS_SERIES.match(n) for n in (says[1], mpn))):
            code = says[1]
        if code and MD.part_relation(code, mpn) != "same" and (MD._apart(code, mpn) or MD._other_ending(code, mpn)):
            return (f"part number: the BOM line's remark {cell.strip()[:60]!r} names {code}, another part than its number {mpn}: check which of the "
                    "two the line is, then fix the BOM line")
        if says and not says[1] and (c := heard(says[0])):
            return re.sub(r"\b(BOM(?: line's)?|the) description", r"\1 remark", c, count=1)
    return None


# a column of numbers: the part's own at another shop, a line's or a drawing's
_NUMBER_TITLE = re.compile(r"(?<![a-z])(?:mpn|mfr|mfp|mp|pn|p/n|numbers?|no|nr|ids?|sku|codes?|orders?|refs?|references?|suppliers?|standard|label|name|url|link|source\w*)(?![a-z])")


def _same_tail(a, b):
    """True for another maker's letters before the same type's digits and letters (GD32F103C8T6 / STM32F103C8T6)."""
    a, b = (re.sub(r"^[A-Z]+", "", norm_mpn(t)) for t in (a, b))
    return len(a) > 5 and a == b


def drawn_clash(st, ln):
    """'part kind: ...' when the line was drawn with the symbol of another kind of part than the one built (a capacitor's on a resistor), 'part
    number: ...' with KiCad's symbol of another part (Run.drawn_as compared the two): an AMS1117-5.0 beside the number AMS1117-3.3, an LM339
    beside an LM393. One of the same kind with the same pins is a stand-in (a 1N4007 for a 1N4002: every such line of 589 real lists but three).
    A name KiCad does not know says nothing, but for the number's own type with another ending (an FT232RQ beside an FT232RL)."""
    from . import part_kinds as PK
    from .mpn_decode import _one_or_two, _other_ending
    mpn, own, seen = _number_of(ln), (st.get("symbol") or {}).get("source"), st.get("drawn") or {}
    names = (seen.get("names") or {}) if seen.get("symbol") == own else {}
    for name in _drawn_names(ln) if own else ():
        two = PK.drawn_apart(name, own)
        if two:
            return f"part kind: the BOM line was drawn with the symbol {name}, {two[0]}'s, but the part built is {two[1]}: check which part the BOM line is"
        why = "" if not mpn or names.get(name) == LATER else names[name] if name in names else NOT_COMPARED if _kicad_kind(name)[0] else ""
        why = why or ("one of them is a single part, the other a pair in one package" if _one_or_two(name, mpn) else
                      "one type with another ending, that of another package or grade" if mpn and _other_ending(name, mpn) and not _kicad_kind(name)[0] else "")
        if why:
            return (f"part number: the BOM line was drawn with the symbol {name}, another part than its number {mpn}: {why}: check which of the two "
                    "the line is")
    return None


NOT_COMPARED = "the two could not be compared, KiCad's library did not answer"
LATER = "not compared yet"                                    # (a finished part's, on a run without KiCad: Run.drawn_as)


def _own_volts(text):
    """The voltages that say which part it is in the text on a regulator (its fixed output), a Zener diode, a TVS or a reference."""
    if re.search(r"(?i)\bTVS\b|suppress|transil|zener|\bVREF\b|voltage reference|\brelay", text):
        return _volts_of(text)
    return set() if re.search(r"(?i)\badj|variable|programmable", text) else \
        {v for m in _OUT_VOLT.finditer(text) for v in _volts_of(m.group("a") or m.group("b") or m.group("c"))}


_IN_OR_OUT = re.compile(r"(?i)^V?(I|O)(?:N|UT)?$")                                      # VI, VIN, IN; VO, VOUT, OUT


def drawn_differs(chain, ref, pins, facts):
    """Why KiCad's symbol `ref` is another part's than the one with these pins ({number: name}) and this text (_kicad_facts), '' for a stand-in:
    another kind of part, output voltage or number of them in it, other pins. One more pin past the last (a chip's pad) or a connector's
    shell is no difference. Of a general symbol (Device: D_TVS, Q_NPN) with no pin numbers only the kind counts."""
    from . import crosscheck as X, order_codes as OC, part_kinds as PK
    props = K._props(chain)
    text = f"{props.get('Description') or ''} ; {props.get('ki_keywords') or ''}"
    pair, said, general = facts and PK.apart(text, facts), facts and OC.other_kind(props.get("Description") or "", facts), ref.startswith("Device:")
    if pair and general and "directional" in pair[0]:                              # (KiCad's one TVS symbol is a bidirectional one)
        pair = None
    if pair or said:
        return f"{pair[0]}, not {pair[1]}" if pair else f"its text says {said}, which this part is not"
    a, b = _own_volts(facts or ""), _own_volts(text)
    if a and b and not any(abs(v - w) <= 0.03 * w for v in a for w in b):
        return " / ".join(f"{v:g} V" for v in sorted(b)) + ", not " + " / ".join(f"{v:g} V" for v in sorted(a))
    theirs = {str(n): s for n, s in chain_pins(chain, ref)}
    if not theirs:
        return NOT_COMPARED
    if general and (not any(n.isdecimal() for n in theirs) or set(theirs.values()) == {"A1", "A2"}):         # (D_TVS has two anodes, whatever its part)
        return ""
    alone = {n for n in set(pins) ^ set(theirs) if (n.isdecimal() or not re.fullmatch(r"(?i)MP\d*|SH\d*|S\d*|EP|PAD|TAB", n)) and
             not re.fullmatch(r"(?i)shield|shell", str({**theirs, **pins}[n]))}          # (a socket's shell: 6 on KiCad's older USB lands, SH on the newer)
    if alone and alone != {str(min(len(pins), len(theirs)) + 1)}:
        return f"{len(theirs)} pins, not {len(pins)}" if len(theirs) != len(pins) else \
            f"its pins are numbered {', '.join(list(theirs)[:4])}, not {', '.join(list(pins)[:4])}"
    both, name = [n for n in pins if n in theirs], lambda s: _IN_OR_OUT.sub(lambda m: "IN" if m[1].upper() == "I" else "OUT", str(s))
    for d in X.compare_pins([(n, name(pins[n])) for n in both], [(n, name(theirs[n])) for n in both]):
        n = re.match(r"\S+", str(d.get("first") or ""))
        return f"its pin {n[0]} is {theirs[n[0]]}, not {pins[n[0]]}" if n and n[0] in both else "other pins"
    return ""


def _par_safe(makers):
    return " / ".join(makers[:3]) + (" ..." if len(makers) > 3 else "")


def _own_land(names, plain):
    """The first footprint field that names a land of its own rather than the chip size `plain` (R_0603_1608Metric):
    a KiCad footprint name (R_Array_Convex_4x0603, L_Bourns_SRR1210A, a hand-solder variant), an array / shunt / RGB
    name, or a maker's land named KiCad's way (L_Wuerth_WE-PD-Typ-LS_1210). -> that name, or None."""
    from . import stdparts as SP
    for t in names:
        n = SP._strip_lib(t).strip()
        if not n or n == plain:
            continue
        if n in SP.kicad_names() or SP.own_land_name(n):    # a maker land with no chip code read too (R-FX10-1)
            return n
    return None


def _own_notes(rec):
    """A file record's notes without the "shared with" note a sharing part's copy of it carries."""
    return [n for n in rec.get("notes") or [] if not str(n).startswith("shared with ")]


def cost_hint(msg):
    """The datasheet reader's cost-cap refusal names `ecadlib datasheet` options (--estimate, --yes): in the librarian's
    tried lines, the commands that exist for a library run instead."""
    if "max_cost_usd" not in msg:
        return msg
    return re.sub(r";( nothing sent\.)? see --estimate.*$", "; nothing sent: see `ecadlib datasheet estimate "
                  "<plan.json>` for the cost, then raise [datasheet] max_cost_usd in ecadlib.toml", msg, flags=re.I | re.S)


def picked_under(st):
    """The source of the symbol a person's own footprint was picked under ("standard:LED"), "" when the land is no
    person's pick. Pins and pads of that pair were theirs to judge, so a new build keeps the same symbol on the kept
    land (audit 2026-12-21: any edit of the description of such a released part left it with no symbol, held)."""
    rec = st.get("footprint") or {}
    return str(rec.get("chosen_under") or "") if rec.get("chosen") and rec.get("chosen_by") != "assistant" else ""


def picked_land(chain):
    """The land its library names for a symbol somebody picked, '' for one of two pins or fewer: no package has those in another order."""
    from .resolve import symbol_pins
    pins, props = symbol_pins(chain)
    return str(props.get("Footprint") or "").strip() if len(pins) > 2 else ""


def hint_by(st):
    """Whose Footprint property st["hint_fp"] is, also where somebody picked another symbol to be drawn: {"symbol": the one found by the part's number,
    "doubt": how its name was matched, when that needs a look}. {}: none was found."""
    if st.get("hint_by") or not st.get("hint_fp"):
        return st.get("hint_by") or {}
    said = next((m for t in st.get("tried") or [] if (m := re.fullmatch(r"kicad: symbol (\S+) \((.*)\)", str(t)))), None)     # (a record of 0.4.1)
    return {"symbol": f"kicad:{said[1]}", **({"doubt": said[2]} if "check" in said[2] else {})} if said else {}


# package names in KiCad's descriptions that no reader of a list's words knows, and what the name of a footprint must have for each: a TVSOP is a TSSOP with 0.4 mm
# pitch, DO-213AA is the small MELF, and four or six leads bent flat from a DIP (SMDIP) are no small outline (compared with all 18,186 symbols, 2026-12-24)
_KICAD_WORDS = ((r"TVSOP-?\d+", r"_P0\.4mm"), (r"DO-?213-?AA", r"MiniMELF"), (r"DO-?213-?AB", r"(?<!Mini)(?<!Micro)MELF"), (r"S[OS]\w{0,3}-?\d+", r"^(?!SMDIP)"))
# "MELF" alone is DO-213AA at Microchip and the larger DO-213AB at others: (what a text must say of the land built, what it must not say) for the name in KiCad's words
_MELF = [r"(?i)DO-?213-?AB", r"(?i)DO-?213-?AA|mini-?melf|SOD-?80|LL-?34"]
_TWO_MAKERS = {"DO-213AA": _MELF, "DO-213AB": _MELF[::-1]}


def says_other_package(ref, props):
    """What KiCad's own description of a symbol names when that is another package than the footprint the same symbol names ('a 14-pin DIP outline' for
    MSP430G2231IN14 on TSSOP-14, 'SOIC-16W' for Si8663BD-B-IS on the 3.9 mm SOIC-16), else ''. Either of the two can be the wrong one, so such a symbol
    does not confirm its own footprint (package_unconfirmed). Not a count its land's name says too (DIP-7 of DIP-8-N7, which leaves one lead out; a
    MSOP-16(12) of MSOP-12-16), nor a package among several (TO-220/TO-263)."""
    words, full = str(props.get("Description") or ""), str(props.get("Footprint") or "").strip()
    built, lib = full.split(":")[-1], str(ref).split(":")[0]
    words = re.sub(r"\bSOWB-?(?=\d)", "SOIC-", words)                              # (TI's wide SOIC, for MSP430F1122IDW)
    mine = next(iter(_families_named(built)), None)
    wide = re.search(r"\bSO(?:IC|P)?-?\d{1,2}W\b", words)
    if wide and mine and mine[0] == "SO" and mine[2] and mine[2] < 5:
        return wide[0]
    for word, fits in _KICAD_WORDS:
        said = re.search(rf"\b{word}\b", words)
        if built and said and not re.search(fits, built):
            return said[0]
    if re.match(r"TO-\d+", built) and re.search(rf"\b{re.match(r'TO-[0-9]+', built)[0]}\b", words):
        return ""
    name = re.split(r"_(?=[\d.]+x[\d.]+mm|[WP][\d.]+mm)", built)[0]                 # the land's name up to its sizes: every lead count it gives
    counts = {int(n) for n in re.findall(r"(?<![A-Za-z\d])\d+(?![A-Za-z\d])", name)}
    counts |= {mine[1] - 1} if mine and re.search(r"-N\d+$", name) else set()
    if mine and any(f[0] == mine[0] and f[1] != mine[1] and f[1] in counts for f in _families_named(words)):
        return ""
    folder = "Diodes" if lib == "Diode" else "Transistors" if lib.startswith("Transistor") else "ICs"
    said = _outline_clash({"footprint": {"source": f"kicad:{full}"}}, {"folder": folder, "parameters": []}, {"description": words}, {},
                          {"Diode": "D", "LED": "LED"}.get(lib))
    m = re.search(r" (?:names|says) (.+?) \(", said or "")
    return m[1] if m else ""


def hint_symbol(st):
    """The symbol found by the part's number (hint_by), or the one it has."""
    return str(hint_by(st).get("symbol") or (st.get("symbol") or {}).get("source") or "")


def pick_waits(it, st, prop):
    """A symbol somebody picked waits as a change (prop) while the released part has another one: what is asked of its footprint with that change
    (change_gate: `asked`) is not asked of the released part too. Off the plan item and the build record, as after the pick itself
    (resolve.choose). -> True when there was such a question."""
    from .change_gate import asked_of
    asked = {q for q in asked_of(prop or {}) if HL.PICK_ASKS.match(q)} if (it.get("change") or {}).get("state") == "held" else set()
    mine = [e for e in (it, st) if asked & set(map(str, e.get("verify") or []))]
    for e in mine:
        e["verify"] = [v for v in e["verify"] if str(v) not in asked]
    return bool(mine)


def replaced_guess(st):
    """hint_by(st) when that symbol was only a near match of the part's number and somebody picked another one in its place, else None: its land has
    nobody's word any more (review 2026-12-24: the SOIC-8 of the symbol that was replaced went out under the MSOP-8 variant's)."""
    by, sym = hint_by(st), st.get("symbol") or {}
    return by if by.get("doubt") and sym.get("chosen") and sym.get("source") != by["symbol"] else None


def package_asked_once(st, clashes):
    """A datasheet read that a second source confirmed in everything but the package (the BOM, the part search or the part
    number names another one: crosscheck.package_doubt) waits for that one question. When the line checks ask it in
    their own words (_read_clash: 'the land built is ... but the BOM footprint names ...'), the read's general line
    ('datasheet reader output: compare with ...') would send the person to look a second time for the same fault: it is
    taken out, and what the read's review says stays as a note."""
    asked = st.pop("package_asked", None)
    if asked and any("(from the datasheet read)" in c for c in clashes):
        st["verify"] = [v for v in st.get("verify") or [] if v not in asked["verify"]]
        st.setdefault("review", []).extend(asked["review"])


def line_clashes(st, item, ln, row, kind, rerun=False):
    """The source-clash holds of a built part (chip_size_clash and _clashes: the land built against the BOM line's and
    the part search's own package, kind, value and maker), written into its verify list. They read the BOM line, not
    the files, so a re-run asks them again of a part it skips as finished (review 2026-12-06 R3: a description or
    manufacturer edited after the part was released was never looked at, and the part stayed ready where a new run
    holds it). A hold the build itself gave stays until the part is built again (a re-run with no part search would
    otherwise drop the hold the search's package raised). rerun: the part is skipped as finished; the lines such a
    re-run adds are remembered in st["rerun_clashes"] and exactly those are taken out again first on the next one,
    so a line put right is released as it was built and a line edited twice carries one hold, not two. A part held
    when built is never released here: only what a re-run added is ever removed."""
    if rerun:
        prev = st.pop("rerun_clashes", None)
        if isinstance(prev, list) and prev:
            st["verify"] = [v for v in st.get("verify") or [] if v not in prev]
    # review 2026-11-25 (r1 F1): a maker land read in this pass (maker_land) replaced a standard land; the clash
    # checks read only a land whose source names its outline, so they are asked about the land it replaced (the
    # maker land was confirmed to be that package's): a clash the standard land had still holds the part
    cst = dict(st, footprint=st["maker_land_from"]) if st.get("maker_land_from") else st
    try:
        size = chip_size_clash(cst, item, ln, row)
    except Exception as e:                           # noqa: BLE001 -- on a re-run too: a check's own failure holds
        size = f"check: the chip size check could not read this line ({type(e).__name__}): check the part by hand"
    now = list(dict.fromkeys(c for c in [size] + _clashes(cst, item, ln, row, kind) if c))
    others = _other_clashes(cst, item, ln, now)
    package_asked_once(st, now)
    st["connector"], st["connector_doubt"] = connector_lines(st, item, ln)
    if row.get("src_lcsc") or row.get("src_lcsc_mpn") and _passive(item) not in _KIND_WORD:
        st["lcsc_compared"] = ln.get("lcsc")            # (lcsc_unread: no "not compared" note, on a later run either)
    if row.get("src_lcsc_mpn"):
        st["lcsc_part"] = [ln.get("lcsc"), row["src_lcsc_mpn"], row.get("src_lcsc_package"), row.get("src_lcsc")]     # (lcsc_similar)
    st.setdefault("verify", [])
    added = [c for c in now + others if c not in st["verify"]]
    st["verify"].extend(added)
    again = [c for c in added if rerun or c in others or NOT_COMPARED in c]       # (another line's always: the fingerprint holds none of its cells)
    if again:
        st["rerun_clashes"] = [*(st.get("rerun_clashes") or []), *again]
    return now + others


def _other_clashes(st, item, ln, now):
    """The clashes of the part's other BOM lines (_other_lines) with what was built, each with its line's designators: a
    part stands for every line it was made from, so one that would be held alone holds it (audit 2026-12-22: 'CAP 1uF
    0805' on the second of two 0603 lines, or its Package column, was never read). now: what the first line says
    already."""
    from .altium_export import lands_differ
    first = str(ln.get("footprint") or "").strip()
    out, land = [], "" if first else _named_land(st.get("footprint"))
    for x, row in ln.get("other_lines") or ():
        try:
            it, cell = _as_line(item, x), str(x.get("footprint") or "").strip()
            said = [chip_size_clash(st, it, x, row), *_clashes(st, it, x, row, passive_kind(it, x, str(row.get("src_description") or "")))]
            if lands_differ(land, cell) and not any(str(c or "").startswith("footprint:") for c in said):
                said.append(f"footprint: the land built is {land} but the BOM footprint says {cell[:60]!r}: check which package the part has")
            if lands_differ(first, cell):                                        # (altium_export asks which of the two footprints it is)
                said = [c for c in said if " but the BOM footprint says " not in str(c or "")]
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            said = [f"check: the line check could not read this line ({type(e).__name__}): check the part by hand"]
        out += [_of_line(x, c) for c in said if c and c not in now]
    return list(dict.fromkeys(out))


def _as_line(item, x):
    """The plan item with the description, value and maker of one of its other lines, as that line alone gives it."""
    own = {"Value": x.get("value"), "Manufacturer": x.get("manufacturer")}
    return dict(item, description=x.get("description") or "",
                parameters=[dict(p, value=own.get(p["name"]) or p["value"]) for p in item.get("parameters", [])])


def _of_line(x, clash):
    des = " ".join(str(x.get("designator") or "?").split())
    return f"BOM line {des if len(des) <= 40 else des[:40].rstrip(', ') + ' ...'}: {clash}"


def checks_cut_short(st, had, src, e):
    """A source built a symbol or footprint into the part's state and then raised: its checks (a name match's variant
    check, a read's pin table and land checks) never ran to their end, so what it built is never released unseen.
    had: (st["symbol"], st["footprint"]) before the call. Adds one verify line naming each half the call built; used
    by every caller that catches a source's exception (Run.resolve, flush_datasheets, datasheet.fill_plan: review
    2026-12-06 R1, the batch pass and fill_plan released such a part with no hold). -> the halves built."""
    built = [k for k, was in zip(("symbol", "footprint"), had) if st.get(k) and st[k] is not was]
    if built:
        st["cut_short"] = f"{src}: {type(e).__name__}"          # the next run builds the part again (built_anew)
        st.setdefault("verify", [])
        st["verify"].append(f"{' and '.join(built)} from {src}: an error stopped its checks ({type(e).__name__}): "
                            f"compare with the datasheet")
    return built


def _said(cells):
    """A BOM line's or a triage row's cells that say something (state file: the empty ones left out; 0 is a value)."""
    return {k: v for k, v in (cells or {}).items() if v or (v == 0 and v is not False)}


def package_line(item, ln):
    """The part number and the footprint cell of a BOM line: a footprint a person picked (resolve.choose) settles the
    package for these, not for the line as it is corrected later."""
    return [str(_par(item).get("Manufacturer Part Number") or "").strip(), str(ln.get("footprint") or "").strip()]


def _settled_by_pick(fp, item, ln):
    """A person picked the footprint, for this very line."""
    was, now = fp.get("chosen_for") or [None, None], package_line(item, ln)
    return was[0] == now[0] and same_land_cell(was[1], now[1])


def same_land_cell(a, b):
    """Two footprint cells are two spellings of one land: alike but for case, spaces, dashes and underscores ('SOT23'),
    or both name one standard land ('TO-236' and 'SOT-23')."""
    from . import stdparts as SP
    a, b = str(a or "").strip(), str(b or "").strip()
    if a == b or re.sub(r"[\s_-]+", "", a).casefold() == re.sub(r"[\s_-]+", "", b).casefold():
        return True
    if not a or not b or max(len(a), len(b)) > SP.TEXT_MAX:
        return False
    return any(x and x == SP.footprint_for([b], kind)[0] for kind in (None, "D") for x in [SP.footprint_for([a], kind)[0]])


def given_before(item, st):
    """What the first pass was given for a part, for a later step that goes on from its saved state (datasheet.fill_plan)
    -> (item, BOM line, part-search row, kind), as Run.sources_done takes them. item: the plan's, with the BOM's own
    description (a text the run filled in is the part search's or the symbol's, not the BOM's word). A state saved by an
    older ecadlib has no line or row: what it did keep stands in (the BOM's footprint and description, the case the
    search gave), so a package only the BOM names is held there as on a run with no part search."""
    par, fp = _par(item), item.get("footprint") or {}
    kept = st.get("given") if isinstance(st.get("given"), dict) else {}
    line, row, names = kept.get("line"), kept.get("row"), st.get("names")
    if not (isinstance(names, list) and len(names) == 3):          # (no first pass at all: `altium365` / a hand-made plan)
        ref = str(fp.get("bom_ref") or fp.get("ref") or "")
        names = [fp.get("kicad") or "", "" if ref == AL.lib_name(item["name"]) else ref, item.get("description") or ""]
    if not isinstance(line, dict):
        line = {"mpn": par.get("Manufacturer Part Number") or "", "value": par.get("Value") or "", "footprint": names[1] or "",
                "manufacturer": st.get("maker") or par.get("Manufacturer") or "", "description": names[2] or ""}
    if not isinstance(row, dict):
        row = _said({"src_package": st.get("search_case"), "src_package_device": st.get("search_device")})
    return dict(item, description=names[2] or ""), line, row, st["kind"] if "kind" in st else passive_kind(item, line)


class Run:
    def __init__(self, out, http, index, libs, sources, api_key=None, kicad_cache=None, refresh_index=False, gen_step=True,
                 rules=None, reader=None):
        self.out, self.http, self.index, self.libs, self.sources = Path(out), http, index, libs, sources
        self.rules = rules or RU.DEFAULTS
        self.models = self.out / "models"
        for d in ("PcbLib", "SchLib", "KiCad"):
            (self.models / d).mkdir(parents=True, exist_ok=True)
        self.api_key, self.written, self.gen_step = api_key, {}, gen_step
        self.syms, self.hashes = {}, {}               # SchLib path -> symbol dict; kicad_mod -> geometry hash
        self.released = {}                            # the lands released parts hold (change_gate.released_lands)
        self._kicad, self._kicad_args = None, (kicad_cache, refresh_index)
        self.reader, self.waiting = reader, []          # datasheet reader; parts waiting for its batch
        self.looks_after = []                           # parts with a KiCad footprint to look up in the maker's drawing (land_looks)
        self._read_pins, self._easyeda_after = {}, {}   # this run's only (not saved): note_read_pins, easyeda_after

    def kicad(self):
        if self._kicad is None:
            f = Path(self._kicad_args[0] or "")
            held = self._kicad_args[0] and KiCadLibrary._backoff(f.with_name(f.name + ".retry.json"), time.time())
            if self._kicad_args[0] and not self.http.offline and (self._kicad_args[1] or not f.exists()) and \
                    (self._kicad_args[1] or not held):
                getattr(self, "log", print)("  building the KiCad library name index from gitlab.com (first run only, "
                                            "can take a few minutes; cached for 30 days; resumes if it stops) ...")
            self._kicad = KiCadLibrary(self.http, *self._kicad_args)
        return self._kicad

    def rel(self, p):
        return os.path.relpath(p, self.out).replace(os.sep, "/")

    # ---- writers: everything goes through kicad_import's converters
    def put_fp(self, st, text, name, source, http=None, height=None, height_src="", spec=None, model=None, was=None):
        """One file per footprint, shared only by parts whose pads are the same (ecadlib/fp_share.py).
        model: a downloaded 3D model already placed on the footprint (easyeda_model), the part's body and height.
        was: the BOM's name for the land, when the land has another one by now (Library.footprint_now)."""
        bom_name = was or name
        st["land_text"] = text                            # as built, for second_model_agrees
        share = source                                    # what the footprint is: decides sharing and the KiCad licence
        own_h = model["info"].get("height") if model else height    # the part's own body: shared only with one as high
        name, pcb, same, h = FS.pick(self.written, self.models, name, text, share, st["name"], self.out, self.hashes,
                                     own_h, self.released)
        renamed = {"renamed_from": bom_name} if name != bom_name else {}
        if same is not None:                    # (its own file from an earlier run, kept for a skipped part: not shared)
            if same.get("by") != st["name"]:    # another part's file is now this part's too: never rewritten for one
                self.shared_fp = getattr(self, "shared_fp", set()) | {str(pcb).casefold()}    # of them (maker_land)
            st["footprint"] = {**{k: v for k, v in same.items() if k not in ("renamed_from", "chosen", "chosen_by", "chosen_for",
                                                                              "chosen_under")},
                               "notes": _own_notes(same) if same.get("by") == st["name"] else
                               [f"shared with {same['by']}"], "name": name, "hash": h, "hash_v": FS.HASH_V, **renamed}
            _hold_lost_copper(st, name, same.get("notes") or [])
            self._relink(st, bom_name, name)
            return
        pcb, stem = Path(pcb), AL.file_stem(name)
        body = renamed and own_h is not None and any(       # same pads, but another 3D body (R-CV-2)
            FS.base_of(r).casefold() == bom_name.casefold() and FS.same_fp(r, h, share, self.out, self.hashes, text)
            for r in self.written.values())
        notes = [f"named {name}: KiCad has given up the name {was} and has drawn that land's pads anew"] if renamed and was else \
                [f"named {name}: footprint {bom_name} is another part's, with "
                 + (f"another 3D body (this part's is {own_h} mm high)" if body else "other pads")] if renamed else []
        fp, t = K.convert_footprint(text, name, source.split(":", 1)[-1], notes,
                                    K.KICAD_LICENSE if is_kicad_source(share) else "")
        _hold_lost_copper(st, name, notes)
        if model:                               # the source's own 3D model: its shape and height beat any table
            E3.add_body(fp, model["text"], model["info"], model["ref"], notes, embed=self.gen_step)
            warn = E3.checks(model["info"], model["ref"], fp["pads"])
            notes += warn
            st["review"] += warn
        else:
            try:
                K.add_body(fp, t, http, height, False, notes, gen_step=self.gen_step, spec=spec,      # a part-specific
                           height_src=(height_src or "caller") if height else None,                      # height beats the table
                           kind=st.get("kind"), names=st.get("names", ()))
            except ValueError as e:
                notes.append(f"no 3D body: {e}")
        kmod = self.models / "KiCad" / f"{stem}.kicad_mod"
        text = re.sub(r'^(\s*\((?:footprint|module)\s+)("(?:[^"\\]|\\.)*"|[^\s()]+)',     # KiCad links a footprint by its file name,
                      lambda m: m.group(1) + '"' + stem.replace('"', '\\"') + '"', text, count=1)   # Altium by this name: one name
        text = re.sub(r'(\((?:fp_text\s+value|property\s+"Value")\s+)("(?:[^"\\]|\\.)*"|[^\s()]+)',   # Value = the name (KLC F9.1)
                      lambda m: m.group(1) + '"' + stem.replace('"', '\\"') + '"', text, count=1)
        kmod.write_text(text, encoding="utf-8", newline="\n")
        AL.write_pcblib(pcb, [fp], RU.layers(self.rules))
        attr = re.search(r"\(attr ([^()]*)\)", text)             # ('smd', 'through_hole', 'exclude_from_bom')
        st["footprint"] = {"source": source, "file": self.rel(pcb), "kicad_mod": self.rel(kmod), "notes": notes, "by": st["name"],
                           **({"attr": attr[1]} if attr else {}),
                           "name": name, "hash": h, "hash_v": FS.HASH_V, "height": fp.get("height_mm") or None, **renamed,
                           "pads": sum(1 for p in fp["pads"] if p.get("designator")), **land_leads(text),
                           **({"mount_pads": explicit_mount_pads(spec)} if explicit_mount_pads(spec) else {}),
                           **({"model": {"source": f"easyeda:{model['ref']['uuid']}", "url": model["ref"]["url"],
                                         "title": model["ref"]["title"], "credit": EC.CREDIT}} if model else {})}
        self.written[str(pcb)] = st["footprint"]
        self._relink(st, bom_name, name)

    def _relink(self, st, bom_name, name):
        """A footprint renamed after this part's symbol was written: point the symbol's footprint link at it."""
        rec = st.get("symbol") or {}
        path = str(self.out / rec["file"]) if rec.get("file") else ""
        sym = self.syms.get(path)
        if name == bom_name or rec.get("by") != st["name"] or rec.get("chosen") or not sym or sym.get("footprint") != bom_name:
            return
        self.syms[path] = sym = dict(sym, footprint=name)
        AL.write_schlib(path, [sym])
        rec.setdefault("notes", []).append(f"footprint link {name} (the BOM's {bom_name} is another footprint)")

    def put_sym(self, st, sym, source, notes=(), kicad_types=None):
        """kicad_types: {pin number: KiCad type} the .SchLib cannot hold (kicad_only_types), kept with the plan's
        symbol so the KiCad export puts them back."""
        path = self.models / "SchLib" / f"{AL.file_stem(sym['name'])}.SchLib"
        if st.get("kind") in SHARED_KINDS:      # one Resistor / Capacitor / Inductor symbol for every value and size,
            sym = shared_symbol(sym)            # whichever source drew it: no footprint, no one part's MPN
        sym = house_symbol(sym, st)
        fr = st.get("footprint") or {}
        if fr.get("renamed_from") and sym.get("footprint") == fr["renamed_from"]:     # footprint renamed (fp_share)
            sym = dict(sym, footprint=fr["name"])
        # Windows / macOS file systems ignore case: CH340C.SchLib and ch340c.SchLib are one file, so one symbol
        rec = next((r for p, r in self.written.items() if p.casefold() == str(path).casefold()), None)
        if rec is not None:                     # its own file from an earlier run, kept for a skipped part: not shared
            st["symbol"] = dict(rec, notes=_own_notes(rec) if rec.get("by") == st["name"] else [f"shared with {rec['by']}"])
            return
        AL.write_schlib(path, [sym])
        self.syms[str(path)] = sym
        st["symbol"] = {"source": source, "file": self.rel(path), "notes": list(notes), "by": st["name"]}
        if kicad_types:
            st["symbol"]["kicad_types"] = dict(kicad_types)
        self.written[str(path)] = st["symbol"]

    def put_kicad_sym(self, st, chain, name, fp_name, source, extra=(), layout=False, description=""):
        """layout: re-lay plain IC symbols out by the house pin rule (EasyEDA symbols). KiCad library symbols are curated
        and kept as drawn, unless their pin text would overlap in Altium (symbol_layout.text_problems)."""
        notes = []
        sym = K.convert_symbol(chain, name, fp_name, list(extra), None, notes)
        if description:                                # the part's own text, where KiCad's describes a sister (MAX485E's
            sym["description"] = description           # "+-15kV ESD protection" on a MAX485ESA+)
            sym["params"] = [(k, description if k == "Description" else v) for k, v in sym.get("params") or ()]
        npins = len({pr[1]["num"] for pr in sym["prims"] if pr[0] == "pin"})
        clash = SL.text_problems(sym)
        stacked = stacked_pins(sym) if SL.settings(self.rules)["stack_power"] == "none" else []
        if (layout or clash) and SL.wants_layout(npins, self.rules) and SL.is_box_ic(sym) or stacked and SL.is_box_ic(sym):
            sym = SL.relayout(sym, self.rules)
            notes.append(f"{npins} pins grouped by function (ecadlib.symbol_layout)" + (f", {sym['parts']} parts" if sym.get("parts", 1) > 1 else "")
                         + (f"; the drawn symbol's pin text overlapped ({clash[0]})" if clash else "")
                         + (f"; the drawn symbol stacked pins {', '.join(stacked[:3])} on one end ([symbols] stack_power = \"none\")" if stacked else ""))
        elif clash:
            notes.append(f"pin text overlaps ({'; '.join(clash[:3])}); not a plain IC box, so kept as drawn: check it")
        elif stacked:
            notes.append(f"pins {', '.join(stacked[:3])} share one pin end; not a plain IC box, so kept as drawn: check it")
        self.put_sym(st, sym, source, notes,
                     kicad_types=kicad_chain_types(chain) if source.startswith(("kicad:", "local:")) else None)

    def put_picked_sym(self, st, item, chain, source, pin_map=None):
        """A symbol somebody picked (`ecadlib resolve`), as its library draws it: written at the pick, and once more when a person asks for the
        part to be built again (picked_sym_again)."""
        shared, notes, own = st["kind"] in SHARED_KINDS, [], source.startswith(("kicad:", "local:"))
        sym = K.convert_symbol(chain, item["symbol"]["ref"], None if shared else item["footprint"]["ref"],
                               kicad_params(_par(item).get("Manufacturer Part Number", ""), shared, source.startswith("kicad:")), pin_map, notes)
        if pin_map:
            notes.append("pin map " + ", ".join(f"{a}->{b}" for a, b in pin_map.items()))
        self.put_sym(st, sym, source, notes,      # a KiCad symbol's power_out / no_connect, for the KiCad export's read-back
                     kicad_types=kicad_chain_types(chain, pin_map) if own else None)
        st["symbol"].update(chosen=True, **({"own_land": picked_land(chain)} if own else {}), **({"pin_map": dict(pin_map)} if pin_map else {}))

    def picked_sym_again(self, st, item, kind, again):
        """A symbol somebody picked stays when its part is built again. again (--refresh: a person asks for it): it is converted anew, so that a
        newer converter reaches it (review 2026-12-24: the advice to build the part again did nothing for it), unless its file is another
        part's too. A library that does not answer leaves it as it was picked."""
        from .resolve import load
        rec = st["symbol"]
        path = str(self.out / rec["file"])
        if not again or self.written.get(path) is not rec or kind in SHARED_KINDS or not str(rec.get("source") or "").startswith(("kicad:", "local:")):
            return
        try:
            chain = load(rec["source"], "symbol", self)[0]
            del self.written[path]
            self.put_picked_sym(st, item, chain, rec["source"], rec.get("pin_map"))
            st["symbol"].update({k: rec[k] for k in ("chosen_by",) if rec.get(k)})
        except Exception as e:                           # noqa: BLE001 -- the file as it was picked stays
            st["symbol"] = self.written[path] = rec
            st["tried"].append(f"resolve: {rec['source']} could not be read again ({type(e).__name__}): kept as it was picked")

    # ---- per part
    def resolve(self, item, ln, row, keep=None, again=False):
        """keep: halves a person chose with `ecadlib resolve` ({kind: state record}); they are not re-fetched (again: a symbol is,
        picked_sym_again)."""
        par = _par(item)
        mpn = par.get("Manufacturer Part Number", "")
        st = {"name": item["name"], "symbol": None, "footprint": None, "tried": [], "review": [], "verify": [],
              "found": {}, "hint_fp": "",
              "maker": par.get("Manufacturer", "") if RC._filled(par.get("Manufacturer")) else ""}   # not "N/A"
        for k, rec in (keep or {}).items():
            st[k] = rec
            st["tried"].append(f"resolve: {k} {rec['source']} chosen by "
                               f"{'your assistant' if rec.get('chosen_by') == 'assistant' else 'user'} (kept)")
        if ln.get("altium_mpn_source") == "Alternate" and ln.get("footprint"):   # alternate_footprint: the land
            st["alternate"] = True                     # is the base part's until the alternate's own read says so
        both = two_readings(ln.get("value"))
        if both:                                             # '4,700pF': 4.7 pF or 4.7 nF, so a person says which
            st["verify"].append(f"value {ln['value'].strip()} reads two ways: {both[0]} or {both[1]}; write it without the comma")
        dnp = (row.get("status") or "").startswith("dnp")   # not assembled, but still on the schematic and the PCB:
        # built from the free sources, no paid datasheet read. A read by the calling assistant ([datasheet] reader =
        # "assistant", MCP) is free, so a DNP line is read too: else its symbol and footprint never come and nothing
        # says why (MCP test 2026-12-20: ESP32-C3FH4 at Qty 0 got its PDF through put_datasheet, was told "it reads
        # ESP32-C3FH4 from this PDF and lists the read it needs", and no read was ever listed)
        rd = getattr(self, "reader", None)
        free_read = (getattr(rd, "assistant", None) is not None if rd is not None else
                     str(((getattr(self, "rules", None) or {}).get("datasheet") or {}).get("reader") or "") == "assistant")
        if dnp:
            st["tried"].append("DNP line: built for the schematic/PCB (not assembled), from the free sources only"
                               + (" (your assistant's datasheet read is free, so it is asked)" if free_read else ""))
        search = str(row.get("src_description") or "")       # what the part search calls the part ('CAP TANT ...')
        own_symbol_ref(item, ln, search)
        kind, fp_name, sym_name = passive_kind(item, ln, search), item["footprint"]["ref"], item["symbol"]["ref"]
        if kind == "LED" and self.many_pads(ln.get("footprint"), item["footprint"].get("kicad")):
            kind = None                         # 'LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm' has four pads: no two-pin LED, so
            #                                     it is looked up by its part number like any other part
        st["passive"], st["folder"] = is_passive_part(item, ln), item.get("folder")
        st["kind"], st["names"] = kind, [item["footprint"].get("kicad") or "", ln.get("footprint") or "", item.get("description") or ""]
        st["search_device"] = "" if row.get("src_several") or easyeda_case(row) else str(row.get("src_package_device") or "")
        st["search_case"] = "" if row.get("src_several") or easyeda_case(row) else str(row.get("src_package") or "")
        sensor_hold(st, item, ln, row, kind)
        had = (st["symbol"], st["footprint"])
        try:
            self.local(st, row, kind, fp_name, sym_name)
        except Exception as e:
            st["tried"].append(f"local library: failed ({type(e).__name__}: {e})")
            checks_cut_short(st, had, "the local library", e)   # what an error cut short is never released unseen
        if (st["symbol"] or {}).get("chosen"):
            self.picked_sym_again(st, item, kind, again)
            if st["footprint"] and "kicad" in self.sources:      # both halves are somebody's: no source is asked below, but what KiCad says of
                try:                                              # the number (its datasheet link) is the part's as before
                    self.src_kicad(st, item, ln, row, kind, mpn, fp_name, sym_name)
                except Exception as e:                            # noqa: BLE001
                    st["tried"].append(f"kicad: failed ({type(e).__name__}: {e}{_where(e)})")
        self.note_read_pins(st, None)                    # (an earlier pass's read of this part is not this one's)
        plan = build_order(self.sources, facts=True)    # EasyEDA builds last (build_order); at its own place in the
        for i, s in enumerate(plan):                     # order it gives only its facts ("easyeda-facts")
            if st["symbol"] and st["footprint"]:
                if "easyeda" in plan[i:] and st.get("easyeda_lcsc"):
                    st["tried"].append(f"easyeda {st['easyeda_lcsc']}: not needed (the other sources built the part; "
                                       "EasyEDA, held for a person's look whenever it is used, is asked last)")
                break
            if dnp and s == "datasheet" and not free_read:
                continue
            if s == "easyeda" and getattr(getattr(self, "reader", None), "defer_easyeda", False):
                # `ecadlib datasheet estimate`: built now, the part was done, so the run that reads the datasheets
                # skipped it and never read it (nor searched for a datasheet the estimate did not look for)
                st["tried"].append("easyeda: not asked yet: `ecadlib datasheet estimate` prices the datasheet reads and "
                                   "builds nothing from EasyEDA; the run that reads them asks it, for what the read "
                                   "does not build")
                continue
            if s == "easyeda" and any(w[0] is st for w in getattr(self, "waiting", ())):
                # the read waits for the datasheet batch: EasyEDA, asked last, is asked once its answer is in
                # (flush_datasheets), so the read is not thrown away and its pins can check EasyEDA's land
                self.easyeda_after(st, (item, ln, row, kind, mpn, fp_name, sym_name))
                st["tried"].append("easyeda: waits for the datasheet batch's answer (EasyEDA is asked last, and only for "
                                   "what the read does not build)")
                continue
            if s == "easyeda-facts":
                try:
                    self.easyeda_facts(st, ln, row, mpn)
                except Exception as e:                    # noqa: BLE001 -- said again if EasyEDA is asked to build
                    st["tried"].append(f"easyeda: its part data could not be read ({type(e).__name__}: {e})")
                continue
            had = (st["symbol"], st["footprint"])
            try:
                getattr(self, f"src_{s}")(st, item, ln, row, kind, mpn, fp_name, sym_name)
            except Exception as e:            # one bad source or part must not stop the run
                msg = cost_hint(str(e)) if s == "datasheet" else str(e)
                if isinstance(e, D.AssistantPending):   # no failure: the read waits for your assistant, said plainly
                    st["tried"].append(f"{s}: {e}")     # (it was "failed (AssistantPending: ...)": e2e 2026-12-07)
                else:
                    st["tried"].append(f"{s}: failed ({type(e).__name__}: {msg}{_where(e)})")
                checks_cut_short(st, had, s, e)
        if id(st) not in self.__dict__.get("_easyeda_after", {}):   # (a part EasyEDA is asked for after the batch
            for k in ("easyeda_answer", "easyeda_mismatch", "easyeda_lcsc"):   # keeps them till then; the run's own
                st.pop(k, None)                                                # notes: not kept in state)
            self.note_read_pins(st, None)
        return self.sources_done(st, item, ln, row, kind)

    def sources_done(self, st, item, ln, row, kind):
        """The last step for a part, whichever way it was made: resolve (one librarian run) and datasheet.fill_plan (the
        app's second click, the web page, the KiCad window, the MCP server's paid read, `datasheet batch PLAN`) both end
        here, so a check added to finish_part is asked on every route (audit 2026-12-21 REL-1: fill_plan never asked
        the package hold or the line's clashes, and released a SOT-323 part on the BOM's SOT-23). The BOM line and the
        part search's row are kept in the state for the step that comes back to this part (given_before). A read that
        waits for the datasheet batch: the checks wait for its answer too (_flush_one). -> st"""
        self.keep_given(st, item, ln, row)
        if any(w[0] is st for w in getattr(self, "waiting", ())):
            self.__dict__.setdefault("_finish_after", {})[id(st)] = (item, ln, row, kind)
            return st
        return self.finish_checked(st, item, ln, row, kind)

    @staticmethod
    def keep_given(st, item, ln, row):
        """The BOM line and the part search's row in the state, with the part number they are of (left out: none): a read
        asked for once the plan has another number is not checked against them (datasheet._kept_line)."""
        new, was = json.loads(json.dumps({"line": _said(ln), "row": _said(row)}, default=str)), st.get("given")
        if not isinstance(was, dict) or {k: was.get(k) for k in new} != new:     # (the same line come back to: its number stays)
            st["given"] = {**new, **({"part": mpn} if (mpn := D._plan_line(item)[1]) else {})}

    def finish_checked(self, st, item, ln, row, kind):
        """finish_part, where a check's own failure holds this part and never stops the others. -> st"""
        try:
            self.finish_part(st, item, ln, row, kind)
        except Exception as e:                        # noqa: BLE001
            st["verify"].append(f"check: the line check could not read this line ({type(e).__name__}): check the "
                                "part by hand")
        return st

    def finish_part(self, st, item, ln, row, kind):
        """What is checked once the sources are done with a part: the BOM's land against the symbol's, the line's own
        clashes, a package only the BOM names, the part's description. Called through sources_done only, and again by
        the app's second step on the state of the first, so these see the land as built; a line said before is not
        said twice. -> st"""
        bom_fp, fp, sym = str(ln.get("footprint") or "").strip(), st.get("footprint") or {}, st.get("symbol") or {}
        settled = _settled_by_pick(fp, item, ln)                      # a person picked the footprint, for this very line
        if st.get("hint_fp") and not settled and not replaced_guess(st) and bom_fp and not cell_names_land(bom_fp, st["hint_fp"], kind) and not (
                st.get("listed_land") and cell_names_land(bom_fp, st["listed_land"], "D")):   # R-BF-5: the BOM's land is
            by = st.get("order_code") or {}                                                          # built; the symbol
            other = (f"footprint: the BOM names {bom_fp} but " + (                                   # says another
                f"the letters '{by['code']}' in its part number mean" if by.get("land") else "the symbol found for this part number names"
                if sym.get("chosen") and sym.get("source") != hint_symbol(st) else "the symbol's Footprint property is")
                + f" {st['hint_fp']}: check which package the part has")
            if other not in st["verify"]:
                st["verify"].append(other)
        # review 2026-11-25 (r1 F1): a maker land read in this pass (maker_land) replaced a standard land; the clash
        # checks read only a land whose source names its outline, so they are asked about the land it replaced (the
        # maker land was confirmed to be that package's): a clash the standard land had still holds the part
        self.drawn_as(st, ln)
        line_clashes(st, item, ln, row, kind)                 # the line's own sources disagree: never the first read's
        pair = self.picked_sym_land(st, ln, kind)
        if pair and pair not in st["verify"]:
            st["verify"].append(pair)
        picked = settled or fp.get("chosen_by") == "assistant"        # (an assistant's is held for its land)
        try:                                        # Oliver 12-06: a package only the BOM names is held, with the reason
            doubt = None if picked else \
                self.diode_pair_doubt(st, ln, row, str(_par(item).get("Manufacturer Part Number") or "").strip()) \
                or self.package_asked(st, item, ln, row, kind, pair)
            if fp.get("kicad_mod") and st.get("symbol") and not doubt and not picked:
                doubt = listing_clash(st, item, row, (self.out / fp["kicad_mod"]).read_text(encoding="utf-8"), ln)
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            doubt = f"check: the package check could not read this line ({type(e).__name__}): check the part by hand"
        clash = self.own_land_hold(st, item, ln, row, kind)
        doubt = doubt or (None if any(str(v).startswith("footprint: the land built") for v in st["verify"]) else clash)
        if doubt and doubt not in st["verify"]:
            st["verify"].append(doubt)
            if doubt == clash and ln.get("other_lines"):      # (another line's: asked again on every run, as line_clashes does)
                st["rerun_clashes"] = [*(st.get("rerun_clashes") or []), doubt]
        self.library_symbol_check(st, item, ln, row)
        self.sister_land_check(st, item, ln, row)
        from . import kicad_land_check as KL                  # (last: only a part nothing else holds is asked about)
        if KL.applies(st) and hasattr(self, "looks_after") and self.sources:
            self.looks_after.append((st, item, ln, row))      # (KiCad's own: after every read, land_looks; a pick has none)
        else:
            self.kicad_land_drawn(st, item, ln, row)
        self._finish_found(st, row)
        if kind in ("NTC", "PTC", "VAR") and st["footprint"] and st["symbol"]:   # nothing else describes it (a BOM
            from . import stdparts as SP                    # line with only the MPN, no part search): what it is and
            size = SP.chip_size(str(st["footprint"].get("source") or "").split(":")[-1], strict=True)   # its size
            what = {"NTC": "NTC thermistor", "PTC": "PTC thermistor", "VAR": "Varistor"}[kind]
            if size and not str(size).startswith("conflict"):
                st["found"].setdefault("description", (f"{what}, {size}", "the part number's series and the land built"))
        return st

    def picked_sym_land(self, st, ln, kind):
        """'footprint: ...' when somebody picked a symbol that its library draws for another land than the one built, else None. The land built
        can still be the one of the symbol that was replaced, and a package can number its pins in another order (review 2026-12-24: such a
        part went out with no question). No list of what is another package: it says what is the same (same_picked_land). Not asked of a
        symbol whose library names no land, nor beside a footprint that a person picked too, nor of the symbol that the part's own number finds
        where the list names the land built (finish_part asks that as of any part)."""
        from . import easyeda_check as EK
        from .resolve import load
        sym, fp = st.get("symbol") or {}, st.get("footprint") or {}
        ref, src = str(sym.get("source") or ""), str(fp.get("source") or "")
        cell = str(ln.get("footprint") or "").strip()
        if not sym.get("chosen") or not ref.startswith(("kicad:", "local:")) or not fp.get("kicad_mod") or \
                fp.get("chosen") and fp.get("chosen_by") != "assistant" or \
                ref == hint_by(st).get("symbol") and cell and cell_names_land(cell, src.split(":")[-1], kind):
            return None
        pads, drawn = EK._pads((self.out / fp["kicad_mod"]).read_text(encoding="utf-8")), "a land that could not be looked up"
        try:
            if "own_land" not in sym:                    # (picked under 0.4.1, which did not keep it)
                sym["own_land"] = picked_land(load(ref, "symbol", self)[0])
            drawn = sym["own_land"]
            if not drawn or self.same_picked_land(ref, drawn, src, pads, kind):
                return None
        except Exception:                                # noqa: BLE001 -- a land that cannot be read is not shown to be the same
            pass
        built = src.split(":")[-1]
        if not src.startswith(("kicad:", "standard:")):              # (a name that says little, or none: its pads too)
            built = {"datasheet": "the one read from the datasheet", "easyeda": f"EasyEDA's {built}"}.get(src.split(":")[0], built) + (
                f" ({EK.pads_said(pads)})" if pads else "")
        which = ", ".join(x for x in (ref.partition(":")[2], HL.map_said(sym)) if x)        # (a yes for this symbol is none for the next one)
        return f"footprint: the symbol picked ({which}) is drawn for {drawn.split(':')[-1]} but the land built is {built}: check which package the part has"

    def older_pick(self, st, item, ln, row, kind):
        """The questions about the footprint beside a symbol that somebody picked, for a part that this run does not build: 0.4.1 released it and
        asked nothing (its record has no `own_land`). They go into the record as if it had been built now, so they are asked once."""
        sym, fp = st.get("symbol") or {}, st.get("footprint") or {}
        if not sym.get("chosen") or "own_land" in sym or not str(sym.get("source") or "").startswith(("kicad:", "local:")) or \
                fp.get("chosen") and fp.get("chosen_by") != "assistant":
            return
        if sym.get("pin_map") or sym["source"] != hint_symbol(st):
            st.pop("kicad_pair", None)                   # (0.4.1 left it: no longer KiCad's own symbol on the land that symbol names)
        ask = self.picked_sym_land(st, ln, kind) or replaced_guess(st) and self.package_asked(st, item, ln, row, kind)
        if ask and HL.PICK_ASKS.match(ask) and ask not in st["verify"]:
            st["verify"].append(ask)

    def package_asked(self, st, item, ln, row, kind, pair=None):
        """package_unconfirmed, with this part's datasheet and the rules of this library."""
        return package_unconfirmed(st, item, ln, row, kind,   # (st: a maker land a read confirmed is not asked)
                                   pdf=lambda: self.package_pdf(item, ln, row, st),
                                   unnumbered=not RU.asks_part_number(getattr(self, "rules", None)), pair=pair)

    def same_picked_land(self, sym_src, drawn, src, pads, kind):
        """True when the land built (src, its pads) is the one that the library of a picked symbol names (drawn): by KiCad's names of the two when
        each means the other's package (as finish_part asks a BOM's name) and they have the same pad numbers (a SOT-223's tab is pad 4 or
        pad 2), and a land that has no name of KiCad's by its pads, numbered and placed alike."""
        from . import easyeda_check as EK, stdparts as SP
        from .kicad_import import load_footprint
        own, built, (lib, _, name) = sym_src.startswith("local:"), src.split(":")[-1], drawn.rpartition(":")
        if own and src == f"local:{drawn}":
            return True
        mine = next((p for r in self.libs or () for p in Path(r).rglob(f"{glob.escape(name)}.kicad_mod") if p.parent.name == f"{lib}.pretty"), None) \
            if own else None
        lib = lib or str(SP.kicad_names().get(name) or "")
        named = not mine and src.startswith(("kicad:", "standard:")) and SP.kicad_names().get(name) == lib
        if named and plain_land(built) == plain_land(name):
            return True
        a, b = pads, EK._pads(mine.read_text(encoding="utf-8") if mine else load_footprint(f"{lib}:{name}", self.http)[0])
        if named:
            return cell_names_land(built, name, kind) and cell_names_land(name, built, kind) and {p[0] for p in a} == {p[0] for p in b}
        return EK._many_pads_fit(a, b, True) and EK._many_pads_fit(b, a, True)

    def own_land_hold(self, st, item, ln, row, kind):
        """The hold of a footprint from the person's own library that is not the package named (own_land_clash), or None; the
        notes go to the review. A re-run asks it again of a part it skips, as line_clashes: a part search may answer only now.
        A person's pick is asked too, as one of KiCad's is (an assistant's is held for its land already)."""
        fp = st.get("footprint") or {}
        if not str(fp.get("source") or "").startswith("local:") or fp.get("chosen_by") == "assistant":
            return None
        try:
            text = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
            clash, note = own_land_clash(st, item, ln, row, kind, text)
            for x, said in (ln.get("other_lines") or ()) if not clash else ():      # (every line of the part: _other_clashes)
                other = own_land_clash(st, _as_line(item, x), x, said, kind, text)[0]
                clash = clash or other and _of_line(x, other)
            way = own_direction_note(st, item, text, self.symbol_pins(st))
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            return f"check: the own footprint check could not read this line ({type(e).__name__}): check the part by hand"
        for n in (note, way):
            if n and n not in st.setdefault("review", []):
                st["review"].append(n)
        return clash

    def sister_land_check(self, st, item, ln, row):
        """A symbol of KiCad's matched by its name and a suffix brings the land KiCad drew for the part it is named after.
        PCA9306DP1,125 got PCA9306DP's (998 replay 2026-12-22): the part search calls both '8-TSSOP', but NXP's ordering
        table lists one as SOT505-1 and the other as SOT505-2, 0.9 mm narrower over its leads. When the datasheet's tables
        give the two type numbers different outlines (package_text.sister_outlines), the land is the other type's and the
        part is held. The suffix alone never holds: most are only a reel's. Asked of a PDF on hand (the name's own check,
        variant_agrees, has just had it); nothing is downloaded for it."""
        from . import package_text as PX
        fp = st.get("footprint") or {}
        ref, land = hint_symbol(st), str(fp.get("source") or "")      # (picking another symbol does not change whose land it is)
        mpn = str(_par(item).get("Manufacturer Part Number") or "").strip()
        hint = str(st.get("hint_fp") or "").split(":")[-1]
        if not ref.startswith("kicad:") or not land.startswith(("kicad:", "standard:")) or not mpn or not hint or \
                hint != land.split(":")[-1] or fp.get("chosen"):
            return
        name = ref.split(":")[-1]
        if norm_mpn(name) == norm_mpn(mpn) or not norm_mpn(mpn).startswith(norm_mpn(name)):
            return
        try:
            data, link = self.check_only_pdf(item, ln, row, st, mpn, download=False)
            got = PX.sister_outlines(PX.page_texts(data)[0], name, mpn) if data else None
        except Exception as e:                         # noqa: BLE001 -- a check that breaks says nothing of the land
            st["tried"].append(f"kicad: {ref}: its land was not compared with the ordering table ({type(e).__name__}: {e})")
            return
        if got:
            st["verify"].append(f"footprint: {land.split(':', 1)[1]} is KiCad's land for {name} ({got['theirs']}), but the "
                                f"datasheet lists {mpn} as {got['ours']}, another package (page {got['page']} of {link}): "
                                f"use the land of {got['ours']}")

    def library_symbol_check(self, st, item, ln, row):
        """KiCad's own symbol for this part (taken by its name, asked nothing before 2026-12-22) held against the maker's
        pin table (ecadlib.symbol_check: the PDF's text, no model, no cost): a pin the datasheet clearly names otherwise
        holds the part, with the pin and both names. The PDF is downloaded for it when none is on hand (free; 4 of 54
        released chips carried a wrong pin of KiCad's own, 2026-12-22: check_only_pdf); with none to be had nothing
        changes but a note. A pin the symbol hides as not
        connected under a port pin's own name ('NC/PA9') holds with no PDF. Nothing found, no PDF, a table that is not
        read: as before. A symbol a person picked, and one variant_agrees confirmed against the PDF, are not asked."""
        from . import symbol_check as SC
        from .release_check import _filled
        rec = st.get("symbol") or {}
        ref = str(rec.get("source") or "")
        if not ref.startswith("kicad:") or ref.startswith("kicad:Device:") or rec.get("chosen") or rec.get("chosen_by"):
            return
        ref, mpn = ref[len("kicad:"):], _par(item).get("Manufacturer Part Number", "")
        try:
            pins = SC.drawn_pins(K.load_symbol(ref, self.http)[0])
            hidden = SC.hidden_signals(pins)
            if hidden:                                 # (said again below, better, when the datasheet names them)
                st["verify"].append(f"symbol {ref} hides {', '.join(f'pin {n} ({nm})' for n, nm in hidden[:6])} as not "
                                    "connected, though its name is a port pin's: check the pins against the datasheet")
            if len([1 for p in pins if p[1] and p[3] is False]) < SC.LEAST or \
                    any(t.startswith(f"kicad: {ref} for ") and " confirmed: " in t for t in st["tried"]):
                if not any(t.startswith(f"kicad: {ref} for ") and " confirmed: " in t for t in st["tried"]):
                    st["tried"].append(f"kicad: {ref}: not compared with the datasheet: it names fewer than {SC.LEAST} "
                                       "pins, too few to know its pin table by")
                    theirs, ours = st.get("sym_maker") or "", str(ln.get("manufacturer") or row.get("src_manufacturer") or "")
                    said = (f"pins: KiCad drew {ref.split(':')[-1]} after {theirs}'s part and this one is {ours.strip()}'s: nothing "
                            "compared their pin order, which makers of one number nearly always share")
                    if theirs and _filled(ours) and len(pins) > 2 and not P.same_maker(theirs, ours) and \
                            said not in st.setdefault("review", []):
                        st["review"].append(said)      # (audit 2026-12-21, P8: a remark; a hold would stop right parts only)
                return                                 # (or confirmed against the PDF already)
            data, link = self.check_only_pdf(item, ln, row, st, mpn)
            if not data:
                st["tried"].append(f"kicad: {ref}: not compared with the datasheet: {link}")
                return
            got = SC.check_pdf(data, pins)
        except Exception as e:                         # noqa: BLE001 -- a check that breaks says nothing of the symbol
            st["tried"].append(f"kicad: {ref}: its pins were not compared with the datasheet ({type(e).__name__}: {e})")
            return
        if got["status"] == "contradicted":
            if {n for n, _ in hidden} <= {p[0] for p in got["pins"]}:
                st["verify"] = [v for v in st["verify"] if not v.startswith(f"symbol {ref} hides ")]
            st["verify"].append(f"symbol {ref} differs from the maker's pin table (page {got['pins'][0][3]} of {link}): "
                                f"{SC.said(got['pins'])}: check the pins against the datasheet")
        else:
            st["tried"].append(f"kicad: {ref}: " + (
                f"nothing in the maker's pin table contradicts it ({got['agree']} of {got['named']} named pins read and "
                f"alike, {link})" if got["status"] == "agreed" else f"not compared with the datasheet: {got['why']}"))

    def kicad_land_drawn(self, st, item, ln, row):
        """A footprint picked by its name (KiCad's, or a standard package's), held against the maker's own package drawing (kicad_land_check says
        which ones and what an answer means; drawing_check compares). The drawing is copied from pictures of the
        datasheet by a read told nothing of the footprint, with the datasheet source's reader, cost cap and cache."""
        from . import kicad_land_check as KL, drawing_check as DC
        was, job = st.pop("land_check", None) or {}, self.__dict__.get("_read_job", {}).pop(st.get("name"), None)   # (the read's own PDF)
        before = KL.earlier_no(dict(st, land_check=was))
        if before:                                   # kept until a look answers, whatever happens below
            st["land_before"] = before
        if was.get("owed") and (was.get("look_job") or was.get("land")) and was["why"] in st["verify"]:    # held only for want of an answer to this
            if [v for v in st["verify"] if v != was["why"]] or not self.sources:      # very question: asked again, unless
                st["land_check"] = was                                                # something else holds the part too
                self.keep_given(st, item, ln, row)
                return
            st["verify"], job = [], job or was.get("look_job")
        read = KL.from_read(st)
        if not read and not KL.applies(st) or self.drawing_check_off():
            return
        fp = st["footprint"]
        land = str(fp["source"]).rpartition(":")[2]
        mpn = str(_par(item).get("Manufacturer Part Number") or "").strip()
        if not self.sources:                         # the last step of a pick (resolve._last_checks) has nothing to look
            if not was and before and not read and \
                    before["land"] == KL.land_print((self.out / fp["kicad_mod"]).read_text(encoding="utf-8"), mpn):
                was = {"result": KL.HELD, "status": "differs", "why": before["why"], "land": before["land"]}
            if was:                                  # with: what the run found of these very pads stands (a picked symbol
                st["land_check"] = was               # was refused on a released part: "the datasheet source is off")
                if was.get("result") == KL.HELD:
                    st["verify"].append(was["why"])
            return
        job = self.read_job_pdf(st, item, ln, row, mpn, job or {}) if read else None
        mark = None
        try:
            text = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
            mark = None if read else KL.land_print(text, mpn)
            v = self.maker_drawings(st, item, ln, row, mpn, land, *([job] if read else []))
            if "lands" in v:
                from . import sheet_says as SY
                owed, pads = v.get("owed"), DC.pads_of(text)
                v = SY.settled(v, job.get("data"), mpn, pads) if read else v       # (by the text of the read's own PDF)
                looked, v = v, DC.verdict(pads, v, named=not read, bare=DC.pegs(text), **({"ends": True} if read and st.get("pads_ends") else {}),
                                                **({"sided": True} if read and st.get("pads_sided") else {}))
                if v.get("pegs") and DC.pegs_drawn(text, looked):
                    v["pegs_drawn"] = True
                if owed:
                    v["owed"] = True
        except D.AssistantPending as e:
            v = {"status": "waiting", "why": [str(e)]}
        except D.APIError as e:                      # busy, no credit, a refused key: says nothing of the part, asked again
            v = {"status": "none", "why": [f"the AI service gave no answer ({str(e)[:120]})"], "owed": True}
        except Exception as e:                       # noqa: BLE001 -- a check's own failure holds the part
            v = {"status": "failed", "why": [f"{type(e).__name__}: {str(e)[:120]}"]}
        seen = st.get("land_witness") or {}
        seen = seen if read and seen and v.get("status") != "failed" and seen.get("land") == KL.land_print(text, "") else {}
        what, said = KL.judge_read(v, bool(st.get("pads_listed")), seen) if read else KL.judge(v, land, fp["source"])
        if mark and before and before["land"] == mark and what == KL.NOTED:     # a no before, and nothing now that settles it
            what, said, v = KL.HELD, before["why"], dict(v, status="differs")
        st["land_check"] = {"result": what, "status": v.get("status"), "why": said, **({"land": mark} if mark and what == KL.HELD else {})}
        if mark and v.get("status") not in ("waiting", "failed"):
            st.pop("land_before", None)              # (answered, or carried on in land_check itself)
        if v.get("owed"):                            # a price comes first (ai_cost.quote): datasheet.fill_plan asks then
            st["land_check"]["owed"] = True
            self.keep_given(st, item, ln, row)
            if read:                                 # what asks the same question again, but for the PDF's own bytes
                st["land_check"]["look_job"] = {k: x for k, x in job.items() if k != "data"}
        line = f"{str(fp['source']).partition(':')[0]}: {said}"
        st["tried"] = [t for t in st["tried"] if t != line] + [line]      # (said once, however often it is asked)
        if what == KL.HELD:
            st["verify"].append(said)

    def read_job_pdf(self, st, item, ln, row, mpn, job):
        """The job of a read's look at the drawing, with the PDF the read was made from: in hand right after the read, else
        fetched again, and only the very same file. (Without one the look says that no PDF is here.)"""
        if job.get("data"):
            return dict(job, sha256=hashlib.sha256(job["data"]).hexdigest())
        try:
            data = self.datasheet_pdf(item, ln, row, st, mpn)[0] if job.get("sha256") else None
        except Exception:                            # noqa: BLE001 -- not to be had: said by the look
            data = None
        return dict(job, data=data) if data and hashlib.sha256(data).hexdigest() == job["sha256"] else job

    def drawing_check_off(self):
        return str(D.settings(self.rules).get("pad_drawing_check") or "auto") == "off"

    def maker_drawings(self, st, item, ln, row, mpn, land, job=None):
        """The maker's drawings of this part's package, as copied from its datasheet -> [drawing], or a verdict dict
        when there is nothing to compare with (which releases as before, with a warning)."""
        none = lambda why: {"status": "none", "why": [why]}
        if job is None and (not mpn or _no_part_number(mpn, item, ln)):
            return none("the line has no maker part number")
        if "datasheet" not in (self.sources or ()):
            return none("the datasheet source is off")
        if self.reader is None:
            try:
                self.reader = D.Reader(self.out, Path(self._kicad_args[0] or self.out / "cache").parent, self.api_key,
                                       self.rules, self.http)
            except D.DatasheetError as e:
                return none(str(e)[:120])
        rd = self.reader
        from . import ai_cost as AC, drawing_read as DRD
        stop = None
        if job is None and getattr(rd, "assistant", None) is None:       # (a read's PDF is here: the look says itself)
            stop = "no AI key to read the drawing with" if not getattr(rd, "key", None) else \
                "library footprints are compared only when you ask for it" if not AC.looks_wanted(self.rules, getattr(self, "looks", None)) else \
                "an AI look at its datasheet costs money and waits for your yes" if getattr(rd, "estimate_only", False) else None
            if stop and not DRD.saved_look(rd, mpn):
                return dict(none(stop), owed=True)
        if job is not None and job.get("sha256") and not job.get("data"):       # (free: asked again at the next run)
            return dict(none("the datasheet the read was made from could not be fetched again"), owed=True)
        if job is not None:                           # never the name the read took: a wrong one would pick the same drawing
            return rd.drawings(job, job.get("package"))
        data, _ = self.datasheet_pdf(item, ln, row, st, mpn)
        if not data:
            return none("no datasheet PDF could be had")
        return rd.drawings({"data": data, "part": mpn, "name": item["name"], **({"only_saved": stop} if stop else {})}, land)

    @staticmethod
    def _finish_found(st, row):
        """The part search's own text and maker (Nexar / DigiKey / Mouser / LCSC) after the sources ran, by priority:
        a KiCad symbol's own description, the part search's, a symbol's family text that lists packages, EasyEDA's."""
        lc = (row.get("lcsc") or "").split(" ")[0]
        if row.get("src_description"):        # the LCSC number names LCSC's own record only, never DigiKey's / Mouser's
            src = _desc_label(row)
            st["found"].setdefault("description", (row["src_description"],
                                                   f"{src} part data {lc if src == 'LCSC/JLCPCB' else ''}".strip()))
        if "kicad_description" in st["found"]:                    # a symbol's family text names its packages: after
            st["found"].setdefault("description", st["found"].pop("kicad_description"))      # the part's own text
        if "easyeda_description" in st["found"]:                  # then the text on EasyEDA's component
            st["found"].setdefault("description", st["found"].pop("easyeda_description"))
        url = str(row.get("src_datasheet") or "").strip()
        if url.startswith(("http://", "https://")) and not row.get("src_several"):   # the part search's link (not a
            src = _desc_label({"src": row["src_datasheet_from"]}) if row.get("src_datasheet_from") else "part search"   # clone's)
            st["found"].setdefault("datasheet", (url, "the part search" if src == "part search" else
                                                  f"{src} part data {lc if src == 'LCSC/JLCPCB' else ''}".strip()))
        if row.get("src_manufacturer"):        # the maker a part search lists for this exact MPN (one maker only: an MPN
            src = _desc_label({"src": row.get("src_manufacturer_from", "")})       # sold by clones too fills nothing)
            st["found"].setdefault("manufacturer", (row["src_manufacturer"],
                                                    f"{src} part data {lc if src == 'LCSC/JLCPCB' else ''} (exact MPN)".replace("  ", " ")))

    def local(self, st, row, kind, fp_name, sym_name):
        ls, lf = (row.get("local_symbol") or "").split(" ")[0], (row.get("local_footprint") or "").split(" ")[0]
        pick = (st["symbol"] or {}).get("chosen")            # (somebody picked another one to be drawn: src_kicad)
        if ls and not kind and (pick or not st["symbol"]):
            lib, name = ls.split(":", 1)
            f = next((p for r in self.libs for p in Path(r).rglob(f"{lib}.kicad_sym")), None)
            if f:
                chain, _ = K.load_symbol(f"{f}:{name}", None)
                st["hint_fp"] = K._props(chain).get("Footprint", "")
                if not pick:
                    self.put_kicad_sym(st, chain, sym_name, fp_name, f"local:{ls}")
                    self.note_content(st, "symbol", ls)
                how = re.search(r"\((.*)\)\s*$", row.get("local_symbol") or "")
                doubt = how.group(1) if how and "check" in how.group(1) else ""       # matched on the Comment / Value,
                if doubt and (not pick or st["symbol"]["source"] == f"local:{ls}"):   # the MPN a variant (R-BF-6)
                    st["verify"].append(f"symbol {ls} matched by {doubt}")
                st["hint_by"] = {"symbol": f"local:{ls}", **({"doubt": doubt} if doubt else {})}
        if lf and lf in self.index.footprints and not st["footprint"]:
            text = Path(self.index.footprints[lf]["path"]).read_text(encoding="utf-8")
            spec = SPECS / f"{lf.split(':')[-1]}.json"
            hm = json.loads(spec.read_text(encoding="utf-8")).get("height_max") if spec.exists() else None
            self.put_fp(st, text, fp_name, f"local:{lf}", None, F.dim(hm)[2] if hm else None, f"package spec {spec.name}")
            self.note_content(st, "footprint", lf)
        if ls or lf:
            st["tried"].append(f"local library: symbol {'from ' + ls if st['symbol'] else 'not used' if ls else 'none'}, "
                               f"footprint {'from ' + lf if st['footprint'] else 'none'}")

    def note_content(self, st, half, ref):
        """Keep what a symbol or footprint of the user's own library held when the part was built from it (built_anew)."""
        content = self.index.content(half, ref) if st.get(half) and hasattr(self.index, "content") else ""
        if content:
            st[half]["content"] = content

    def _wild_other_pinout(self, lib, mpn, sym_ref, chain):
        """Another x-wildcard name the MPN fits whose pin number -> name map differs from sym_ref's (MCP6L01x-xOT
        against MCP6L01Rx-xOT: V+ and V- swapped), or one that cannot be read to compare; None when every one matches
        (R-SY-1)."""
        alts = lib.wild_alternates(mpn, sym_ref) if hasattr(lib, "wild_alternates") else []
        if not alts:
            return None
        def pinout(ch):
            sym = K.convert_symbol(ch, "x", None, [], None, [])
            return sorted((str(p[1].get("num")), str(p[1].get("name"))) for p in sym["prims"] if p[0] == "pin")
        try:
            mine = pinout(chain)
        except Exception:
            return alts[0]
        for alt in alts:
            try:
                theirs = pinout(K.load_symbol(alt, self.http)[0])
            except Exception:                      # not readable: it cannot be shown to agree
                return alt
            if theirs != mine:
                return alt
        return None

    @staticmethod
    def maker_named(ln, row, how):
        """A KiCad symbol named '<Maker>_<this MPN>' (LED:Inolux_IN-PI554FCH) is this part's own when the part's maker,
        as the BOM or the part search names it, is that maker: -> how without the 'check'. Another or no maker named:
        how as it was (held for a look)."""
        maker = re.search(r"after the maker's name '([^']+)'", how).group(1)
        ours = [m for m in (row.get("src_manufacturer"), ln.get("manufacturer")) if str(m or "").strip()]
        if ours and all(P.same_maker(maker, m) for m in ours):
            return how.replace(" (check the maker)", f" ({', '.join(dict.fromkeys(map(str, ours)))}: the part's maker)")
        return how

    @staticmethod
    def ferrite(item, ln, search=""):
        """The line is a ferrite bead: its designators, description, schematic symbol or part number, or the part search's
        description of it (search: 'FERRITE BEAD 600 OHM 0603 1LN'), say so (stdparts.is_ferrite)."""
        from . import part_kinds as PK, stdparts as SP
        drawn = "ferrite bead" if any(PK.shows(name) == "a ferrite bead" for name in _drawn_names(ln)) else ""
        words = " ".join(str(x or "") for x in (item.get("description"), ln.get("description"), search, ln.get("value"), drawn))
        return SP.is_ferrite(ln.get("designator"), words, _par(item).get("Manufacturer Part Number", ""))

    def src_kicad(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        """KiCad's library. A symbol somebody picked stays the part's (pick), but the part number is looked up all the same: what came with KiCad's
        own symbol of it when the part was first built (its land, its datasheet link, the questions about its name) comes again, so the part
        stays the one that was picked (review 2026-12-24: it was built again without its footprint)."""
        lib = self.kicad()
        if not lib.symbols:
            st["tried"].append(f"kicad: library index unavailable ({lib.error})")
            return
        sym_ref = how = fp_ref = fp_how = None
        own, pick = False, st["symbol"]["source"] if not kind and (st["symbol"] or {}).get("chosen") else None
        now = lib.footprint_now(ln.get("footprint", ""), kind)         # KiCad's own name of an earlier version, or EAGLE's
        now_how = f"BOM footprint name: today's KiCad land for {str(ln.get('footprint') or '').split(':')[-1]}"
        if kind:
            sym_ref, how = PASSIVE[kind][0], "generic passive symbol"
            if kind in SENSOR_KINDS:
                how = "KiCad's own symbol for this kind of part (thermistor / varistor)"
            if kind == "R" and RU.resistor_style(self.rules) == "us" and "Device" in lib.symbols.get("R_US", ()):
                sym_ref = "Device:R_US"                # [symbols] resistor = "us": the zigzag symbol
            if kind == "L" and self.ferrite(item, ln, row.get("src_description")) and "Device" in lib.symbols.get("FerriteBead", ()):
                sym_ref, how = "Device:FerriteBead", "ferrite bead symbol"
            pkg = package_of(item["footprint"].get("kicad") or fp_name, item.get("description"))
            if not pkg and kind in ("R", "C", "L"):    # no package in the BOM: the size the maker's part number states
                from . import stdparts as SP           # (RC0603FR-0710KL is an 0603), before any converted source
                mk, size = SP.mpn_size(mpn, str(ln.get("manufacturer") or st.get("maker") or ""))
                pkg = size if size and mk in ("", kind) else None
            elif not pkg and kind in SENSOR_KINDS:     # a thermistor / varistor series' size code (NCP18: 0603)
                from . import stdparts as SP
                pkg = SP.sensor_size(mpn)
            names = [ln.get("footprint", ""), item["footprint"].get("kicad") or fp_name]
            named = next((lib.footprint(n) for n in names if lib.footprint(n)), None)
            if named:                              # the land the BOM names, as named (R-BF-4): L_Bourns_SRR1210A is
                fp_ref, fp_how = named, "BOM footprint name"            # not L_1210, R_Array_.. not a 2-pad R_0603
            elif now:
                fp_ref, fp_how = now, now_how
            elif kind == "CP":                     # a tantalum by its case (footprint text, KEMET T491 / AVX TAJ code)
                from . import stdparts as SP
                land, why = SP.tantalum_land([ln.get("footprint", ""), item["footprint"].get("kicad") or ""], mpn,
                                              item.get("description") or ln.get("description") or "")
                if land and lib.footprint(land) and "same copper" not in why:    # another height's land (stdparts.
                    fp_ref, fp_how = lib.footprint(land), why       # TANT_SIZE_LAND) carries KiCad's 3D body at the
                                                                    # wrong height: the standard source builds it
            elif PASSIVE[kind][1] and pkg in IMP2MET:
                guess = PASSIVE[kind][1].format(pkg, IMP2MET[pkg])
                other = _own_land(names, guess.split(":")[-1])
                if other:                          # a land of its own the index does not have: no package guess
                    st["tried"].append(f"kicad: the BOM names the land {other}, not in the KiCad index; "
                                       f"not guessed as {guess.split(':')[-1]} by package")
                else:
                    fp_ref, fp_how = lib.footprint(guess), f"by package {pkg}"
        elif not st["symbol"] or pick and not st.get("hint_by"):       # (the person's own library has this part: local)
            sym_ref, how = lib.find_symbol(mpn)
            own = bool(sym_ref)                        # this part's own symbol, not a generic one
            if sym_ref and "after the maker's name" in how:
                how = self.maker_named(ln, row, how)
            if not sym_ref and not pick:
                sym_ref, how = lib.generic_connector(ln.get("value", ""))
        chain = None
        if sym_ref and (pick or not st["symbol"]):
            named = []
            chain, _ = K.load_symbol(sym_ref, self.http, notes=named)
            st["tried"] += [f"kicad: {n}" for n in named]
            props = K._props(chain)
            st["hint_fp"] = st["hint_fp"] or props.get("Footprint", "")
            if str(props.get("Datasheet", "")).startswith("http"):
                maker = P.maker_from_url(props["Datasheet"])
                st["sym_maker"] = maker or ""                  # whose part KiCad drew (its Footprint is that maker's)
                from .release_check import _filled             # the part's maker: the BOM's, else the one listing's
                ours = str(ln.get("manufacturer") or "").strip()
                ours = (ours if _filled(ours) else "") or str(row.get("src_manufacturer") or "").strip()
                if maker and ours and not P.same_maker(maker, ours):   # another maker's sheet is not this part's
                    st["tried"].append(f"kicad: {sym_ref}'s datasheet link is {maker}'s and this part is {ours}'s: not "
                                       "taken as its datasheet")
                else:
                    st["found"].setdefault("datasheet", (props["Datasheet"], f"KiCad symbol {sym_ref}"))
                # the symbol named after this very part (its MPN, or that plus a packing code) links its maker's
                # datasheet: www.ti.com for NE555D. A wildcard or near name can be another maker's part: not used.
                # The part search speaks first: its one maker fills it (below), and when it lists this MPN under
                # several makers (clones), the link's maker is used only if it is one of them.
                listed = [m for m in str(row.get("src_makers") or "").split("; ") if m]
                # A diode number sold in SMA, SMB and SMC cases (diode_series_land) is every maker's own part: with
                # several listed, KiCad's link does not say who made this one (audit 2026-12-21, P3)
                many = DO214_LAND.fullmatch(str(props.get("Footprint") or "").split(":")[-1]) and (
                    len(listed) > 1 or row.get("src_several") or "several makers sell" in str(row.get("notes") or ""))
                if maker and own and not many and (how.startswith("exact name") or how.startswith("name + packing suffix")) \
                        and not row.get("src_manufacturer") and (not listed or any(P.same_maker(maker, m) for m in listed)):
                    host = re.match(r"https?://([^/:]+)", props["Datasheet"]).group(1)
                    st["found"].setdefault("manufacturer", (maker, f"the datasheet link of KiCad symbol {sym_ref} ({host})"))
            shared = kind in ("R", "C", "CP", "L")            # one generic symbol for every value: no MPN, no footprint link
            if props.get("Description") and own:     # a generic symbol's "Resistor" / "Light emitting diode" /
                from .kicad_index import PKG_RE   # one that names packages ('..., DIP-8/SOIC-8/TO-99-8') describes the
                key = "kicad_description" if PKG_RE.search(props["Description"]) else "description"    # family: the
                st["found"].setdefault(key, (props["Description"], f"KiCad symbol {sym_ref}"))  # part's own text first; "Generic
                # connector ..., script generated" describes the symbol, not this part
            near = not shared and "(check the variant)" in how
            if not pick:
                self.put_kicad_sym(st, chain, sym_name, None if shared else fp_name, f"kicad:{sym_ref}", kicad_params(mpn, shared),
                                   description=str(item.get("description") or (row or {}).get("src_description") or "").strip() if near else "")
            st["tried"].append(f"kicad: symbol {sym_ref} ({how})")
            had = len(st["verify"])
            if "(check the package)" in how and self.package_tag_agrees(st, item, ln, row, kind, mpn, sym_ref):
                pass                               # MPN + the package tag of its own land, which the case names
            elif "(check the case)" in how and self.case_agrees(st, item, ln, row, kind, mpn, sym_ref):
                pass                               # the part search's case for this exact MPN is the symbol's land
            elif self.order_code_agrees(st, item, ln, row, kind, mpn, sym_ref, chain, how):
                pass                               # its maker's letters for the very part, or the very land, KiCad draws
            elif "check" in how and "(check the maker)" not in how and \
                    self.variant_agrees(st, item, ln, row, kind, mpn, sym_ref, chain):   # (another maker: a person looks)
                pass                               # the case and the datasheet's pin table confirm this variant
            elif "check" in how:                   # a near name: a person checks it before it is released
                st["verify"].append(f"symbol {sym_ref} matched by {how}")
            elif own and "x wildcards" in how:
                other = self._wild_other_pinout(lib, mpn, sym_ref, chain)
                if other:
                    st["verify"].append(f"symbol {sym_ref} matched by {how}, but the MPN also fits {other}, whose "
                                        f"pinout differs (check the variant)")
            if st["hint_fp"]:                      # whose land that is, and whether its name was only a near match (replaced_guess)
                says = says_other_package(sym_ref, props) if own and st["hint_fp"] == props.get("Footprint") else ""
                st["hint_by"] = {"symbol": f"kicad:{sym_ref}", **({"doubt": how} if len(st["verify"]) > had else {}), **({"says": says} if says else {})}
            if pick and pick != f"kicad:{sym_ref}":
                del st["verify"][had:]             # (another symbol is drawn: the question is about the land only, package_unconfirmed's)
            if own and not st.get("order_code"):   # (a line that calls it another kind of part: order_code_clash)
                st["order_code"] = {"symbol": sym_ref, "mpn": mpn, "code": "", "facts": _symbol_facts(sym_ref, props, mpn, row)}
            left = lib.left_open(mpn, sym_ref, f"{ln.get('description') or ''} {ln.get('other_cells') or ''}",
                                 props.get("Description") or "") if own and ln.get("mpn_from") else ""
            if left:
                st["verify"].append(f"part number: the BOM line gives none, and its {ln['mpn_from']} {mpn} is the name of more than one "
                                    f"part ({left}): put the whole part number in the part number column")
        elif not st["symbol"]:
            st["tried"].append(f"kicad: no symbol named like {mpn or '(no MPN)'}")
        if st["footprint"]:
            return
        bom_fp = ln.get("footprint", "")
        from . import stdparts as SP
        for cand, why in ((fp_ref, fp_how), (lib.footprint(bom_fp), "BOM footprint name"),     # the BOM's land first (R-BF-5)
                          (now, now_how),
                          (lambda: self.listed_diode_land(st, item, ln, row, mpn, sym_ref, chain),
                           "the land the part search's case names for this exact part"),
                          (lib.footprint(st["hint_fp"]), "the package its part number names" if (st.get("order_code") or {}).get("land")
                           else "symbol's Footprint property"),
                          (None if kind else lib.footprint_by_mpn(mpn), "footprint named after the MPN"),
                          (None if kind not in (None, "L") else lib.footprint_by_series(mpn, stem_ok=kind == "L"),
                           "footprint named after the MPN's series"),
                          (None if kind else lib.footprint_by_maker_number(mpn, (row.get("src_manufacturer"),
                                                                                  ln.get("manufacturer"))),
                           "footprint named after the maker and the MPN"),
                          (lambda: self.measured_land(st, lib, ln, row, kind, item), "the part search's measurements"),
                          (None if kind or bom_fp or not_plain_header(row.get("src_dims")) else
                           lib.footprint(SP.header_land(row.get("src_description") or ln.get("description"))),
                           "footprint named by the description (a plain pin header)"),
                          (lib.footprint_by_prefix(bom_fp.split(":")[-1]), f"shortest KiCad name starting with '{bom_fp}'")):
            if callable(cand):                     # (asked only when nothing above named a land)
                cand = cand()
            if cand:
                text, _ = K.load_footprint(cand, self.http)
                old = cand == now and "_HandSolder" in cand      # (an old name tells the size of pads the land no longer has)
                self.put_fp(st, text, cand.split(":")[-1] if old else fp_name, f"kicad:{cand}", self.http, was=fp_name if old else None)
                st["tried"].append(f"kicad: footprint {cand} ({why})")
                named = why.startswith("footprint named after") and not bom_fp and land_named_after(cand, mpn, kind, search_case(row))
                twin = named and lib.same_number_land(cand, lambda r: K.load_footprint(r, self.http)[0])
                if twin:                               # (the number does not say which of the two is this part's: a guess)
                    why += f", but another KiCad land has that number too, {twin}"
                if named and not twin:                 # KiCad's land for this very part
                    st["tried"].append(f"kicad: {cand} is named after {mpn} itself (or its series and a value code): "
                                       f"its maker's own land, no look needed")
                elif why == "footprint named after the maker and the MPN" and not bom_fp and \
                        re.fullmatch(r"\d{4,6}", str(mpn).strip()):
                    # (footprint_by_maker_number: one land, the whole number right after the maker's name, and every
                    # maker the BOM and the part search name is that maker)
                    st["tried"].append(f"kicad: {cand} is named after the maker and {mpn}: its maker's own land, no "
                                       "look needed")
                elif why == "footprint named after the MPN's series" and not bom_fp and \
                        self.colour_code_only(st, item, ln, row, mpn, cand):
                    pass                               # what follows the land's name is the housing's colour
                elif why.startswith(("shortest", "footprint named")):   # a guess by name or text: held until a person looks
                    st["verify"].append(f"footprint {cand} chosen by {why}: compare with the datasheet land pattern")
                elif why == "symbol's Footprint property":
                    other = self.other_makers_land(st, ln, row, kind, mpn, cand)   # (a Diode series' one
                    # land: diode_pair_doubt, once the sources are done)
                    if other:
                        st["verify"].append(other)
                elif why == "BOM footprint name" and st["hint_fp"] and not cell_names_land(cand, st["hint_fp"], kind):
                    self.listed_diode_land(st, item, ln, row, mpn, sym_ref, chain)     # (the listing may name the BOM's)
                if cand == lib.footprint(st["hint_fp"]) and str((st.get("symbol") or {}).get("source") or "").startswith("kicad:") and \
                        (not pick or pick == hint_symbol(st) and not st["symbol"].get("pin_map")):
                    st["kicad_pair"] = cand            # KiCad's own symbol-and-land pair, whoever names the land (release
                    #                                    check: its N.C. pads, and which end pad 1 is)
                return
        st["tried"].append(f"kicad: no footprint for '{bom_fp or fp_name}'")

    def easyeda_facts(self, st, ln, row, mpn, quiet=True):
        """EasyEDA's component for the line's LCSC number -> (lcsc, data, parsed result), or None (said in tried unless
        quiet). Fills what it tells of the part (st["found"]: its datasheet link, maker, LCSC number, description,
        package) and keeps the answer for src_easyeda. Asked at EasyEDA's place in the source order even though EasyEDA
        builds last (build_order), so the sources after that place (the datasheet read: its link) see these facts as
        before. A component that is another part than the BOM's MPN fills nothing and is said once in review."""
        if "easyeda_answer" in st:
            return st["easyeda_answer"]
        say = (lambda m: None) if quiet else st["tried"].append
        m = re.match(r"C\d+", ln.get("lcsc") or row.get("lcsc") or "")
        if not m:
            say("easyeda: no LCSC number")
            return None
        lcsc = m.group(0)
        r = self.http.get(P.EasyEDA.URL.format(lcsc), headers=P.EasyEDA.HEADERS)
        if not r.ok:
            say(f"easyeda {lcsc}: {r.error or f'HTTP {r.status}'}")
            return None                               # (not kept: asked again when EasyEDA is to build)
        data = r.json()
        res = P.parse_easyeda(data, P.SourceResult("easyeda", lcsc=lcsc))
        if not res.found:
            say(f"easyeda {lcsc}: no component")
            return None
        st["easyeda_answer"] = None
        bare = norm_mpn(mpn) == norm_mpn(lcsc)      # the dialog's "type an LCSC number": the number is the MPN too
        if mpn and res.mpn and not bare and norm_mpn(res.mpn) != norm_mpn(mpn):
            st["easyeda_mismatch"] = f"easyeda {lcsc}: is {res.mpn}, BOM says {mpn}; not used"
            fix = f"LCSC {lcsc} is {res.mpn}, not {mpn}: fix the BOM's LCSC number"
            if fix not in st["review"]:
                st["review"].append(fix)
            say(st["easyeda_mismatch"])
            return None
        result = data["result"]
        url = (result.get("lcsc") or {}).get("url") or ""
        if url.startswith("http"):
            st["found"].setdefault("datasheet", (url, f"EasyEDA {lcsc} (lcsc.url)"))
        # the maker of the BOM's own LCSC number only; for a number a part search found, the triage's one-maker
        # answer (src_manufacturer, resolve) fills it: the search's first hit among clones is not this part's maker
        if res.manufacturer and P.lcsc_number(ln.get("lcsc")) == lcsc:
            st["found"].setdefault("manufacturer", (res.manufacturer, f"EasyEDA {lcsc}"))
        st["found"].setdefault("lcsc", (lcsc, f"EasyEDA {lcsc}" + ("" if ln.get("lcsc") else " (LCSC number found by ecadlib, not in the BOM)")))
        if res.extra.get("description"):       # after the part search's LCSC / distributor text (resolve)
            st["found"].setdefault("easyeda_description", (res.extra["description"], f"EasyEDA {lcsc}"))
        if res.package:
            st["found"].setdefault("package", (res.package, f"EasyEDA {lcsc}"))
        st["easyeda_lcsc"], st["easyeda_answer"] = lcsc, (lcsc, data, res)
        return st["easyeda_answer"]

    def src_easyeda(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        had = "easyeda_answer" in st
        got = self.easyeda_facts(st, ln, row, mpn, quiet=False)
        if got is None:
            if had and st.get("easyeda_mismatch"):     # found at EasyEDA's place in the order, said now
                st["tried"].append(st["easyeda_mismatch"])
            return
        lcsc, data, res = got
        result = data["result"]
        got, used, verdict = [], False, None
        if not st["footprint"]:
            pkg = (result.get("packageDetail") or {})
            notes = []
            text = EC.footprint_to_kicad(pkg.get("dataStr") or {}, pkg.get("title") or fp_name, notes)
            text = FT.tidy(text, notes)                       # to the rule book: silk reference, pin 1, rounded pads
            head = ((result.get("dataStr") or {}).get("head") or {}).get("c_para") or {}
            verdict, why = self.easyeda_land(st, item, ln, row, kind, mpn, fp_name, text,
                                             [pkg.get("title"), head.get("package"), res.package])
            if verdict == "reject":                  # nor its symbol: EasyEDA numbered it for that footprint
                st["tried"].append(f"easyeda {lcsc}: footprint {pkg.get('title', '')} not used, nor its symbol: {why}")
                return
            from . import easyeda_check as EK            # a lead the datasheet's read lists that the land built has no
            lacks = EK.read_pins_problem(why[1] if verdict == "standard" else text, *self.read_pins_of(st))   # pad
            if lacks:                                    # for: built only because the package the BOM or a part search
                st["verify"].append(f"footprint: the land built has {lacks}: check the package against the datasheet")
            if verdict == "standard":                # EasyEDA's pads, numbered as the standard land, other sizes
                ref, std, sp, h, how = why
                self.put_fp(st, std, fp_name, f"standard:{ref}", None, h, "standard package table", sp)
                got.append(f"footprint {ref} (EasyEDA's {pkg.get('title', '')} is that package, numbered alike, "
                           f"with other pad sizes: the standard land is built; {how})")
                land, diode = ref.split(":")[-1], kind in ("D", "LED") or "_SMD:D_" in ref
                asked = (land, diode, "D" if diode else kind)
                if not self.standard_line(st, item, ln, row, kind, mpn, fp_name)[0]["footprint"] and not (
                        _search_confirms(row, *asked) or _mpn_names_package(st, item, ln, row, *asked)):
                    # EasyEDA's own label alone chose the package (audit 2026-12-21, REL-8): its own land would wait for
                    # a person, and so does the standard land built for the same label. (Said as a package only the BOM
                    # names, by its LCSC number: a person's pick of another symbol does not clear it.)
                    label = str(pkg.get("title") or head.get("package") or res.package).replace("'", "")[:50]
                    st["verify"].append(f"package: only this BOM says which package {mpn or lcsc} has (its LCSC number {lcsc}, "
                                        f"EasyEDA's {label!r}; land built: standard:{ref}) and no part search has confirmed "
                                        f"it: add a free DigiKey or Mouser key (docs/part-lookup-keys.md) and run again so "
                                        f"ecadlib can confirm it, or compare the land with the datasheet and release the "
                                        f"part yourself")
                if st.get("kind") in SHARED_KINDS or kind in SHARED_KINDS:
                    # a chip R / C / L takes the one shared symbol whatever source drew it: EasyEDA's adds nothing,
                    # and the standard source's symbol needs no person's look
                    st["tried"].append(f"easyeda {lcsc}: " + ", ".join(got) + "; symbol left to the standard source")
                    return
            else:
                model = self.easyeda_model(st, pkg.get("dataStr") or {}, lcsc)
                self.put_fp(st, text, fp_name, f"easyeda:{lcsc}", None, model=model)
                st["footprint"]["notes"] = notes + st["footprint"]["notes"]
                got.append(f"footprint {pkg.get('title', '')}" + (f" ({why})" if why else ""))
                used = True
        if not st["symbol"] and not used and st["footprint"] and verdict is None:
            # another source built the land (KiCad by the BOM's footprint): EasyEDA's symbol is numbered for EasyEDA's
            # own footprint, so it is used only when that footprint's pads are this land's, numbered alike
            from . import easyeda_check as EK
            pkg = (result.get("packageDetail") or {})
            try:
                theirs = EC.footprint_to_kicad(pkg.get("dataStr") or {}, pkg.get("title") or fp_name, [])
                built = (self.out / st["footprint"]["kicad_mod"]).read_text(encoding="utf-8")
                alike, how = EK.pads_placed_alike(theirs, built)
                if alike:                            # and of one package size (a standard land built first, now that
                    alike, why = EK.same_frame(theirs, built)    # EasyEDA is asked last: BUK7M10-40EX's SOT-1210)
                    how = why or how
            except Exception as e:
                alike, how = False, f"not compared ({type(e).__name__})"
            if not alike:
                st["tried"].append(f"easyeda {lcsc}: symbol not used: EasyEDA's footprint {pkg.get('title', '')} is "
                                   f"not this part's land numbered alike ({how}), and its symbol is numbered for it")
                return
        if not st["symbol"]:
            ds = result.get("dataStr") or {}
            if not ds.get("shape") and result.get("subparts"):
                st["tried"].append(f"easyeda {lcsc}: multi-unit symbol (subparts) not converted")
            else:
                notes = []
                desc = item.get("description") or row.get("src_description") or res.extra.get("description") or ""
                text = EC.symbol_to_kicad(ds, sym_name, fp_name, {"MPN": mpn, "LCSC": lcsc, "Manufacturer": res.manufacturer,
                                                                  "Description": desc}, notes)
                chain = [K._find_symbol(sexpr.parse(text), sym_name)]
                self.put_kicad_sym(st, chain, sym_name, fp_name, f"easyeda:{lcsc}", [("MPN", mpn)] if mpn else [], layout=True)
                st["symbol"]["notes"] = notes + st["symbol"]["notes"]
                got.append("symbol")
                used = True
        if used:
            st["found"].setdefault("credit", (EC.CREDIT, f"EasyEDA {lcsc}"))
        st["tried"].append(f"easyeda {lcsc}: " + (", ".join(got) or "nothing needed"))
        if used:                               # a converted EasyEDA part is held until a person has compared it
            st["verify"].append(f"EasyEDA {lcsc} conversion: check pads and pins against the datasheet (native converter, format assumed)")

    def easyeda_land(self, st, item, ln, row, kind, mpn, fp_name, text, names):
        """An EasyEDA footprint (text) checked against what is known of the part's package without it (live benchmark
        2026-12-07: 10 parts built wrong, all from EasyEDA footprints) -> (verdict, detail):
        ("reject", why): not used, nor EasyEDA's symbol. Its package (EasyEDA's own name for it: names) is another
            standard land than the line's; or its pads are not the standard land's pads numbered alike (a mirrored,
            renumbered or other-pin-count land); or its pad numbers do not fit the pin count a package
            name gives (the BOM's, the part search's or EasyEDA's own: easyeda_check.count_problem); or it has no pad
            for a lead the part's datasheet read lists (a read that was not built: note_read_pins,
            easyeda_check.read_pins_problem), unless a standard land the BOM or a part search names, not EasyEDA,
            vouches for it (then the land is built and held, naming the lead: src_easyeda).
        ("standard", (kicad ref, text, spec, height, how)): the standard land's pads numbered alike, sized otherwise:
            the standard land is built instead (ecadlib's checked land) and EasyEDA's symbol is kept.
        ("easyeda", how or None): used as it is (the standard land within the benchmark's tolerances, or no standard
            land and nothing against it)."""
        from . import easyeda_check as EK, stdparts as SP
        names = [str(n) for n in names if str(n or "").strip()]
        line, k, desc, case = self.standard_line(st, item, ln, row, kind, mpn, fp_name, easyeda_ok=True)   # (a check:
        #                         EasyEDA's footprint against the land its own listing's package names may only refuse)
        said_by_line = [str(x) for x in (ln.get("footprint"), item["footprint"].get("kicad"), st.get("hint_fp"),
                                         "" if row.get("src_several") else row.get("src_package"))   # (not a clone's)
                        if str(x or "").strip()]
        for n in said_by_line + names:               # each package name on its own: the BOM's LQFP-100 against
            why = EK.count_problem(text, [n])        # EasyEDA's 144 pads (LCSC listed the 144-pin part's land)
            if why:
                return "reject", f"it has {why}"
        own = said = None
        for n in names + [re.sub(r"_L\d.*$", "", n) for n in names]:   # EasyEDA's own package name, as the standard
            r = resolve_standard([n], "", "", k, mpn, "")                 # table reads it (with its _L..-W.. sizes,
            if r["footprint"]:                                            # else without them: SC-70-5_L2.0-W1.25..)
                own, said = r, n
                break
        if own and line["footprint"] and own["footprint"] != line["footprint"] \
                and not SP._same_land([own["footprint"], line["footprint"]]):
            return "reject", (f"its package {said!r} is {own['footprint']}, this line's is {line['footprint']} "
                              f"({line['fp_how']})")
        use = line if line["footprint"] else own
        why = EK.read_pins_problem(text, *self.read_pins_of(st))   # a lead the datasheet's read lists, no pad for it
        if why and not (line["footprint"] and self.standard_line(st, item, ln, row, kind, mpn, fp_name)[0]["footprint"]):
            return "reject", f"it has {why}"         # (FDMT800100DC: the drain pad the read numbers 9, EasyEDA's 8), and
        #                                              only EasyEDA's land or its own package label vouches for it (a
        #                                              standard land the BOM's or a part search's own text names does:
        #                                              built, and held with the lead it lacks: src_easyeda)
        if not use:                                  # (the pin counts were checked above)
            return "easyeda", None
        land = use["footprint"]
        sp = SP.spec(land)
        std, _ = SP.build(land, RU.density_for(sp, self.rules))
        alike, how = EK.pads_placed_alike(text, std)
        if not alike:
            return "reject", f"against the standard land {land} ({use['fp_how']}): {how}"
        if EK.lands_within(text, std):
            return "easyeda", f"the standard land {land}: {how}"
        frame, why = EK.same_frame(text, std)
        if not frame:                                # SC-70-5 pads near SOT-23-5's: another package
            return "reject", f"against the standard land {land} ({use['fp_how']}): {why}"
        if k in ("D", "LED", "CP") or re.match(r"(?:D|LED|CP)_", land):
            # a polarized part: which end EasyEDA's symbol calls pin 1 is not known to be the standard land's (KiCad's
            # pad 1 = cathode / +): its own land stays with its own symbol, held for a person's look as every
            # EasyEDA conversion is
            return "easyeda", f"the standard land {land}'s pads, sized otherwise; polarized, so kept with its symbol"
        h = F.dim(sp["height_max"])[2] if sp.get("height_max") else None
        return "standard", (use["kicad_ref"], std, sp, h, use["fp_how"])

    def easyeda_model(self, st, data, lcsc):
        """The EasyEDA footprint's own 3D model (STEP), downloaded and placed on the footprint (ecadlib.easyeda_3d), or
        None: no model named, the download failed or the file is not a STEP (the generated model or box is used)."""
        ref = E3.model_ref(data)
        if ref is None:
            st["tried"].append(f"easyeda {lcsc}: no 3D model named")
            return None
        text, why = E3.fetch(self.http, ref)
        if text is None:
            st["tried"].append(f"easyeda {lcsc}: 3D model {ref['uuid']} not downloaded ({why}); package model made here instead")
            return None
        try:
            placed, info = E3.place(text, ref)
        except ValueError as e:
            st["tried"].append(f"easyeda {lcsc}: 3D model {ref['uuid']} not used ({e})")
            return None
        st["tried"].append(f"easyeda {lcsc}: 3D model {ref['title'] or ref['uuid']}, height {info['height']} mm")
        return {"text": placed, "info": info, "ref": ref}

    def standard_line(self, st, item, ln, row, kind, mpn, fp_name, easyeda_ok=False):
        """What the standard source makes of this line: (stdparts.resolve result, kind, description, case text).
        easyeda_ok: EasyEDA's own package label counts as the case (easyeda_land's check only; easyeda_case)."""
        from . import stdparts as SP
        bom_desc = " ".join(dict.fromkeys(str(x) for x in (item.get("description"), ln.get("description")) if x))
        case = self.case_from_search(st, item, ln, row, easyeda_ok)
        desc = " ".join(x for x in (bom_desc, row.get("src_description") if case and   # the source that gave this
                                    row.get("src_package_from") == row.get("src_description_from") else "") if x)   # case
        k = kind or SP.part_kind(item["folder"], item["footprint"].get("kicad") or fp_name, desc, ln.get("designator"))
        way = tvs_direction(row)
        if way:                                    # the part search files one TVS channel as one way or both ways
            desc = f"{desc} {way}".strip()
        if case and (k == "CP" or k == "C" and SP.POLAR_CAP.match(SP._norm(mpn))):    # a tantalum's size + height
            case = SP.tantalum_search_text(case, row.get("src_height"), mpn)            # name its EIA case
        if item.get("generic_hold") and not mpn and k != "CP":   # a no-MPN R / C whose line is not understood: no chip
            res = {"footprint": None, "kicad_ref": None, "symbol": None, "fp_how": item["generic_hold"],
                   "sym_how": "not a generic passive (see the footprint)"}
        else:                                      # review 2026-11-23: the Value cell is passed as the value (it names
            # no land by itself: '1210' is 1.21 kOhm), with the line's maker (a part-number size rule of another maker
            # is not used) and the part search's own description (what a capacitor is made of)
            res = resolve_standard([st["hint_fp"], ln.get("footprint"), item["footprint"].get("kicad")],
                                   case, str(row.get("src_package_device") or ""), k, mpn, desc,
                                   value=str(ln.get("value") or ""), search=str(row.get("src_description") or ""),
                                   maker=str(ln.get("manufacturer") or st.get("maker") or row.get("src_manufacturer") or ""))
        return res, k, desc, case

    def src_standard(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        """Standard packages and pinouts, built offline (ecadlib.stdparts); fills only what is still missing."""
        from . import stdparts as SP
        res, k, desc, case = self.standard_line(st, item, ln, row, kind, mpn, fp_name)
        got = []
        if not st["footprint"] and res["footprint"]:
            sp = SP.spec(res["footprint"])
            text, _ = SP.build(res["footprint"], RU.density_for(sp, self.rules))
            h = F.dim(sp["height_max"])[2] if sp.get("height_max") else None
            own = re.match(r"tantalum case EIA (\d{4})-(\d{2})\b", str(res.get("fp_how") or ""))
            land = SP.EIA_CASE.search(res["footprint"])
            if res["footprint"] in SP.TANT_LAND.values() and own and land and own.groups() != land.groups():
                h = int(own.group(2)) / 10      # a tantalum on its size's land (stdparts.TANT_SIZE_LAND): the case
                sp = dict(sp, height_max=h)     # tantalum_land matched sets the 3D body's height, not the table land's
            self.put_fp(st, text, fp_name, f"standard:{res['kicad_ref']}", None, h, "standard package table", sp)
            got.append(f"footprint {res['kicad_ref']} ({res['fp_how']})")
        fp_src = str((st["footprint"] or {}).get("source") or "")
        own_land, under = res["footprint"] and fp_src.endswith(":" + res["footprint"]), picked_under(st)
        same_fp = own_land or under.startswith("standard:")
        if res["symbol"] == "R" and RU.resistor_style(self.rules) == "us":
            res["symbol"] = "R_US"
        if res["symbol"] == "L" and k == "L" and self.ferrite(item, ln, row.get("src_description")):
            res["symbol"], res["sym_how"] = "FerriteBead", "ferrite bead symbol"
        read = False
        if not st["symbol"] and not res["symbol"] and same_fp and SP.spec_pins(res["footprint"]) == 3 \
                and SP.transistor_type(desc):
            # a plain transistor of no known family on a three-pad land: its pin order as its own datasheet draws it
            order = self.pin_order(st, item, ln, row, mpn, SP.transistor_type(desc))
            if order:
                res["symbol"], read = f"{SP.transistor_type(desc)}:{order}", True
                res["sym_how"] = f"{mpn}: {SP.transistor_type(desc)}, pins 1-3 = {order} as its datasheet draws them"
        fet = SP.transistor_type(desc)
        if not st["symbol"] and not res["symbol"] and same_fp and SP.spec_pins(res["footprint"]) == 8 \
                and fet in ("NMOS", "PMOS") and re.match(r"SOIC-8_3\.9x4\.9mm_P1\.27mm$", str(res["footprint"])) \
                and not POWER_SO8.search(" ".join(str(x or "") for x in (case, row.get("src_package_device"), desc, mpn))):
            # one MOSFET in a plain SO-8 (no exposed pad): source 1-3, gate 4, drain 5-8, when its own datasheet's pin
            # table or drawing says so and says no other of the orders a maker could print
            order = self.so8_order(st, item, ln, row, mpn, fet)
            if order:
                res["symbol"], read = f"{fet}:{order}", True
                res["sym_how"] = f"{mpn}: {fet} in SO-8, pins 1-8 = {order} as its datasheet prints them"
        diode = SP.single_diode_kind(row.get("src_description") or desc) if k == "D" else None
        if not st["symbol"] and not res["symbol"] and same_fp and SP.spec_pins(res["footprint"]) == 3 and diode:
            # one plain diode on a three-lead land (BAT54, BAS16 in SOT-23): which lead is which as its own
            # datasheet names them in words (ANODE / CATHODE beside the pin numbers, the outline's style table)
            order = self.diode_order(st, item, ln, row, mpn, diode)
            if order:
                res["symbol"], read = f"DIODE3:{diode}:{order}", True
                res["sym_how"] = f"{mpn}: one diode, pins 1-3 = {order} (A anode, K cathode, N not connected) as its datasheet names them"
        shared = k in ("R", "C", "CP", "L")
        text, name = SP.symbol_text(res["symbol"], mpn) if res["symbol"] else (None, None)
        if not st["symbol"] and res["symbol"] and (shared or own_land or under == f"standard:{name}"):
            self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(text), name)], sym_name, None if shared else fp_name,
                               f"standard:{name}", [] if shared or not mpn else [("MPN", mpn)])
            got.append(f"symbol {name} ({res['sym_how']})")
            if ":" in res["symbol"] and not read and not self.pinout_agrees(st, item, ln, row, mpn, text, name):
                # SOT-23 & co: pinouts differ by maker, so a person checks it unless the datasheet's own pin table does
                st["verify"].append(f"symbol pinout {name} from the {mpn} family table (ecadlib.stdparts): check pins 1-3 against the datasheet")
        elif not st["symbol"] and res["symbol"]:
            res["sym_how"] = f"footprint came from {fp_src or 'nowhere'}, not {res['footprint']}: pin numbers not known to match"
        pads = self.pad_numbers(st) if not st["symbol"] and st["footprint"] and k not in SHARED_KINDS + ("LED", "D") else None
        if pads is not None and k in SP.SENSOR_SYMBOL and set(pads) == {"1", "2"} and fp_src.startswith(("kicad:", "standard:")):
            name = SP.SENSOR_SYMBOL[k]                 # a varistor / thermistor on KiCad's own 2-pad land (RV_Disc_..)
            text, name = SP.symbol_text(name, mpn)
            self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(text), name)], sym_name, fp_name, f"standard:{name}",
                               [("MPN", mpn)] if mpn else [])
            got.append(f"symbol {name} (2-pin {SP.SYMBOLS[name][2].lower()}, pads 1 and 2 of {fp_src.split(':')[-1]})")
        elif pads is not None:
            key, how = SP.mechanical_symbol(fp_src, ln.get("designator"), pads,
                                            " ".join(str(x or "") for x in (ln.get("value"), desc, mpn, row.get("src_description"))),
                                            self.land_places(st) if "6" in pads and ":USB_Micro-B_" in fp_src else None)
            if key:                            # a fuse / test point / mounting hole on KiCad's own land of that kind
                text, name = SP.symbol_text(key, mpn)
                self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(text), name)], sym_name, fp_name,
                                   f"standard:{name}", [("MPN", mpn)] if mpn else [])
                got.append(f"symbol {name} ({how}, pads match)")
                land = fp_src.split(":")[-1]
                amps = re.fullmatch(r"\s*(\d+(?:\.\d+)?\s*m?A)\s*", str(ln.get("value") or ""))
                if key in ("Fuse", "Polyfuse") and amps:     # 'Fuse 500mA 1206': the BOM's rating and the land's size
                    st["found"].setdefault("description", (" ".join(x for x in (
                        "PTC resettable fuse" if key == "Polyfuse" else "Fuse", amps.group(1).replace(" ", ""),
                        package_of(land) or "") if x), "the BOM line's value and land"))
                if not mpn and (key.startswith("MountingHole") or key == "Fiducial" or (key == "TestPoint" and land.startswith("TestPoint_Pad"))):
                    st["no_bom_part"] = f"{SP.SYMBOLS[key][2].lower()} ({land}): copper and holes only, nothing to buy"
            else:
                res["sym_how"] = res["sym_how"] if res["symbol"] else how
                drawn = self.land_symbol(st, fp_src, pads, ln.get("designator"), desc)
                if drawn:
                    ref, chain, why = drawn
                    self.put_kicad_sym(st, chain, sym_name, fp_name, f"kicad:{ref}", kicad_params(mpn, False))
                    got.append(f"symbol {ref} ({why})")
        why = [] if st["footprint"] else [f"footprint: {res['fp_how']}"]
        why += [] if st["symbol"] else [f"symbol: {res['sym_how']}"]
        st["tried"].append("standard: " + "; ".join(got + why))

    @staticmethod
    def other_makers_land(st, ln, row, kind, mpn, land_ref):
        """KiCad drew a symbol after one maker's part (its datasheet link: Vishay's sheet for SS34) and gave it a land
        in its Footprint property (D_SMA). Another maker's part of the same number may be in another package (onsemi's
        and Taiwan Semiconductor's SS34 are SMC, and so is Vishay's SS34-E3: KiCad's own pair is not always its
        maker's land either, diode_pair_doubt): unless the part search's case text for this exact MPN names that land, the land is held
        for a look -> why, or ''. A line that names no maker (a BOM with no Manufacturer column, which is common) is
        taken as KiCad's maker's part when no listing names a maker at all, or when the part search lists the number
        under several makers and KiCad's maker is one of them (its Manufacturer is then filled from the symbol's
        datasheet link, src_kicad): one listed entry is that maker's and names no other maker beside it
        (providers.other_makers: 'onsemi / Vishay' or 'onsemi (Vishay second source)' is no Vishay listing). When the
        part search lists it under several makers and KiCad's maker is not one of
        them (SS34 with no maker, listed under Slkor, onsemi and Taiwan Semiconductor, a clone's SMA case first; KiCad's
        is Vishay's), whoever makes it is not KiCad's maker: held. One listing by one maker fills that maker (resolve),
        and its case must name the land as for a named maker."""
        from . import stdparts as SP
        theirs = st.get("sym_maker") or ""
        ours = str(ln.get("manufacturer") or row.get("src_manufacturer") or "").strip()
        if not theirs or (ours and P.same_maker(theirs, ours)):
            return ""      # KiCad's maker unknown (no maker claim to test), or this part is that maker's
        case = re.match(r"SM([ABC])J\d", norm_mpn(mpn))
        if case and str(land_ref).split(":")[-1].startswith(f"D_SM{case[1]}"):
            return ""      # a TVS whose type names its case: SMAJ is the SMA of every maker, SMBJ the SMB, SMCJ the SMC
        if not ours:       # no maker on the line, and no one-maker listing filled one
            listed = [m.strip() for m in str(row.get("src_makers") or "").split(";") if m.strip()]
            if not row.get("src_several") or any(P.same_maker(theirs, m) and not P.other_makers(theirs, m)
                                                 for m in listed):
                return ""  # no listing names a maker, or KiCad's maker is one of those listed (an entry that names
                           # another maker beside it, 'onsemi / Vishay', is not KiCad's maker's): taken as KiCad's
            return (f"footprint {land_ref}: KiCad's symbol is {theirs}'s part; the part search lists {mpn} under " +
                    (f"{_par_safe(listed)}, not {theirs}," if listed else "several makers, none said to be it,") +
                    " and the BOM names no maker, so it may be another maker's part in another package: compare with "
                    "the datasheet")
        land = str(land_ref).split(":")[-1]
        case = "" if easyeda_case(row) else SP.case_text(row.get("src_package"))
        if case and not row.get("src_several"):
            kinds = [kind] + (["D"] if land.startswith("D_") else [])
            if any(SP.footprint_for(["", case], k, mpn)[0] == land for k in kinds) \
                    or SP.names_only(case, land, group=True)[1]:
                st["tried"].append(f"kicad: {land} (KiCad's {theirs} part) is the case {row.get('src_package_from')} "
                                   f"gives for {ours}'s {mpn} ({case})")
                return ""
            return (f"footprint {land_ref}: KiCad's symbol is {theirs}'s part, and {row.get('src_package_from')} gives "
                    f"{ours}'s {mpn} as '{case}': compare with the datasheet")
        # no case text: the package the part number's own ordering code names in this maker's code table (TI / NXP
        # 'PW': the 4.4 mm TSSOP), when it is the very land KiCad drew this symbol on (two namings of one outline;
        # PCA9685BS, a PWP HTSSOP code or a code the table lacks name nothing). The lead count is the land's: KiCad's
        # symbol of this very name is drawn with the part's pins, so its land's count is the part's (a land of another
        # count is not checked against the part here). The maker is the BOM's, the user's statement: its code table
        # is read whether or not that maker is KiCad's (PCA9685PW, BOM Texas Instruments, KiCad's NXP part)
        from . import mpn_decode as MD
        pins = _built_pins(land)
        code = MD.ic_package(mpn, ours, pins) if pins else None        # (ours: this line's maker, named above)
        if code and _names_built(code[0], land, land.startswith("D_"), kind) and _code_names_land(mpn, code, land):
            st["tried"].append(f"kicad: {land} (KiCad's {theirs} part) is the package {ours}'s ordering code "
                               f"'{code[1]}' in {mpn} names ({code[0]})")
            return ""
        return (f"footprint {land_ref}: KiCad's symbol is {theirs}'s part; {ours}'s {mpn} may be in another package "
                f"(no case text confirms it): compare with the datasheet")

    @staticmethod
    def diode_series_land(st, row, mpn, sym_ref, land_ref):
        """KiCad's Diode library draws whole series on one DO-214 land (Diode:SS22 .. SS36 all on D_SMA with Vishay's
        sheets, while Vishay's SS3x are SMC and its SS2x SMB), and makers put such numbers in SMA, SMB or SMC packages.
        So a Diode-library symbol's own land of that family (DO214_LAND: D_SMA, D_SMB, D_SMC and their variants) is
        taken only when the part search's case text for this exact part number (one maker: search_case) names that very
        land as the standard table reads a case (stdparts.footprint_for); otherwise the land is held for a look -> why,
        or ''. Whoever the maker is, named or not. Asked by diode_pair_doubt alone, once the sources are done: what else
        confirms the land (the series letters of SMAJ58A, a listing beside the BOM's own cell) is decided there."""
        from . import stdparts as SP
        land = str(land_ref or "").split(":")[-1]
        if not str(sym_ref or "").startswith("Diode:") or not DO214_LAND.fullmatch(land):
            return ""
        case = search_case(row) if norm_mpn(row.get("src_mpn") or "") == norm_mpn(mpn or "") else ""
        try:
            named = SP.footprint_for(["", case], "D", mpn)[0] if case else None
        except Exception:                          # a case that cannot be read confirms nothing
            named = None
        if named == land:
            st["tried"].append(f"kicad: {land} ({sym_ref}'s own land) is the land {row.get('src_package_from') or 'the part search'}'s "
                               f"case {case!r} for {mpn} names")
            return ""
        return (f"footprint {land_ref}: KiCad draws {sym_ref} and its whole series on this one land; makers put such "
                f"diodes in SMA, SMB or SMC packages, and " +
                (f"the part search's case for {mpn} ({case!r}) does not name it" if case else
                 f"no part search case for {mpn} confirms it") + ": compare with the datasheet")

    def diode_pair_doubt(self, st, ln, row, mpn):
        """KiCad's symbol and its own D_SMA / D_SMB / D_SMC land say nothing of this maker's part (diode_series_land),
        wherever the land was built from (KiCad's library, the standard table) and also when the BOM line names it too:
        that is still a package only the BOM names, and KiCad's pair is no second word for it (audit 2026-12-21, P3:
        SS34 released on SMA for Vishay and onsemi, who sell it in SMC). The land is confirmed by the series name in the
        part number (SMAJ58A: stdparts.series_package, the maker's own coding) and, when the BOM's footprint cell names
        it, by the part search's listing (_search_confirms: its case, or a description that names the land). A part
        already held for its land is not held twice."""
        from . import stdparts as SP
        src, sym = str((st.get("footprint") or {}).get("source") or ""), hint_symbol(st)
        land = src.split(":")[-1]
        if not src.startswith(("kicad:", "standard:")) or not sym.startswith("kicad:") \
                or land != str(st.get("hint_fp") or "").split(":")[-1] \
                or any(str(v).startswith("footprint") for v in st["verify"]):
            return ""
        listed = norm_mpn(row.get("src_mpn") or "") == norm_mpn(mpn) and _search_confirms(row, land, True, "D")
        if f"D_{SP.series_package(mpn)}" == land or listed and str(ln.get("footprint") or "").strip():
            return ""
        return self.diode_series_land(st, row, mpn, sym[len("kicad:"):], src.split(":", 1)[1])

    def listed_diode_land(self, st, item, ln, row, mpn, sym_ref, chain):
        """KiCad's two-pin diode symbol for this part number carries one maker's land in its Footprint property (SS34:
        D_SMA) while the BOM maker's own listing of this exact part number names another standard land (onsemi's SS34:
        'DO-214AB, SMC' -> D_SMC). Then the listed land is built, with KiCad's symbol, rather than KiCad's land held
        as another maker's: the land the standard table names for that case (stdparts.footprint_for, as the standard
        source and other_makers_land read a case), and a two-pin diode has its cathode on pad 1 of every diode land
        (diode_land_numbering). Only when the BOM names the maker and the listing is that maker's (one maker, the exact
        MPN), and nothing on the BOM line names another land, in any spelling (cell_names_other_package: 'SOD-123FL',
        'DO-214-AC', 'SMAF') -> KiCad footprint ref, or None."""
        from . import stdparts as SP
        hint = str(st.get("hint_fp") or "").split(":")[-1]
        bom_maker = str(ln.get("manufacturer") or "").strip()
        listed_by = str(row.get("src_manufacturer") or "").strip()
        if not chain or not sym_ref or not str(sym_ref).startswith("Diode:") or not hint.startswith("D_") \
                or not bom_maker or (listed_by and not P.same_maker(bom_maker, listed_by)) \
                or not hint_symbol(st).startswith("kicad:") or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return None
        case = search_case(row)                    # '' when several makers list it or no listing gave a case
        land = SP.footprint_for(["", case], "D", mpn)[0] if case else None
        if not land or land == hint or not land.startswith("D_") or SP._same_land([land, hint]):
            return None
        for said in (ln.get("footprint"), item["footprint"].get("kicad"), ln.get("description"), ln.get("value")):
            named = _lands_named(str(said or ""), True, kind="D") if str(said or "").strip() else set()
            if named and land not in named or cell_names_other_package(said, land):
                return None                        # the BOM line names another land (in any spelling): a person says which
        try:
            sym = K.convert_symbol(chain, sym_ref.split(":")[-1], None, (), None, [])
            pins = [(pr[1].get("num"), pr[1].get("name")) for pr in sym["prims"] if pr[0] == "pin"]
        except Exception:
            return None
        ref = self.kicad().footprint(land)
        if not ref or not diode_land_numbering("Diode", pins, land):
            return None
        st["tried"].append(f"kicad: {sym_ref}'s own land is {hint}, but {row.get('src_package_from') or 'the part search'}'s "
                           f"listing of {bom_maker}'s {mpn} gives the case {case!r}, the land {land}: that land is built "
                           f"(a two-pin diode has its cathode on pad 1 of every diode land)")
        st["listed_land"] = ref                    # (finish_part: the BOM naming it too is no other package)
        return ref

    def package_tag_agrees(self, st, item, ln, row, kind, mpn, sym_ref):
        """KiCad names some symbols after the part number and the package it is drawn for: Regulator_Linear:
        LD1117S33TR_SOT223 (KiCadLibrary.tagged_names). It counts as this MPN's exact name (no hold) only when the tag
        names the symbol's own land (its Footprint property: SOT223 -> SOT-223-3_TabPin2), the part search found this
        exact MPN (one maker) and its case text names that land, nothing on the BOM line (its footprint, KiCad
        footprint, description or value: the cells listed_diode_land reads) names another package, in any spelling
        (cell_names_other_package: 'D-PAK', 'TO-252-3', '8-SOIC', a lead count not the land's), and the MPN has no
        other tagged KiCad name (another package's). Anything else -> False (held for a look)."""
        from . import pin_text as PT
        name, land = sym_ref.split(":")[-1], str(st.get("hint_fp") or "").split(":")[-1]
        tagged = self.kicad().tagged_names().get(norm_mpn(mpn), [])
        tag = name.rpartition("_")[2]
        if len({t for _, t in tagged}) != 1 or not land or row.get("src_several") \
                or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return False
        mine, count = PT.own_packages([land])
        said = PT.package_words(tag)
        if not said or not all(w in mine and (n is None or n == count) for w, n in said):
            st["tried"].append(f"kicad: {sym_ref}: its package tag '{tag}' does not name its own land {land}")
            return False
        k = kind or ("D" if sym_ref.startswith(("Diode:", "LED:")) else None)
        case = search_case(row)
        device = str(row.get("src_package_device") or "") if case else ""
        named = case_or_device_land(case, device, k) if case else None
        if not case or not (named == land or case_fits_land(case, device, land, self.kicad().footprints)
                            or jedec_case_fits(case, device, land)):
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the part search's case {case!r} does not name its land "
                               f"{land} (still held for a look)")
            return False
        for said_bom in (ln.get("footprint"), item["footprint"].get("kicad"), ln.get("description"), ln.get("value")):
            if not str(said_bom or "").strip():
                continue                                  # the cells listed_diode_land reads: 'TO-252' in the value,
            other = case_land(said_bom, k)                # a case's wording ('8-SOIC (0.154", ...)') in the footprint
            named = _lands_named(str(said_bom), k == "D", kind=k)
            if (other and other != land) or (named and land not in named):
                return False                              # the BOM names another package
            word = cell_names_other_package(said_bom, land)
            if word:                                      # in any spelling ('D-PAK', 'TO-252-3', '8-SOIC')
                st["tried"].append(f"kicad: {sym_ref} for {mpn}: the BOM line names the package {word}, not its land "
                                   f"{land} (held for a look)")
                return False
        st["tried"].append(f"kicad: {sym_ref} is named {mpn} + its package '{tag}', which is its own land {land}, and "
                           f"{row.get('src_package_from') or 'the part search'}'s case {case!r} for {mpn} is that land: "
                           "the exact name")
        return True

    def case_agrees(self, st, item, ln, row, kind, mpn, sym_ref):
        """MPN = a KiCad symbol's name + an onsemi case and reel code (MMBT3904 + LT1G). The part is released on that
        symbol (no hold) only when three things name one land: the code's case (LT1G: SOT-23), the symbol's Footprint
        property, and the part search's case text for this exact MPN (DigiKey's group 'TO-236-3, SC-59, SOT-23-3' names
        SOT-23; one that also names another known land, 'TO-236-3, SOT-323', does not). Every package the BOM's
        footprint, value or description names must be that land too (a BOM 'SC-59' or 'SC-70' holds it). Anything else -> False (held for a look)."""
        from . import stdparts as SP
        land = str(st.get("hint_fp") or "")
        code = re.sub(r"[^A-Z0-9]", "", str(mpn or "").upper())[len(norm_mpn(sym_ref.split(":")[-1])):]
        if ONSEMI_CASE.get(code) != land.split(":")[-1] or not land.startswith("Package_TO_SOT_SMD:") or row.get("src_several") \
                or easyeda_case(row):
            return False
        land = land.split(":")[-1]
        named, only = SP.names_only(row.get("src_package"), land, group=True)
        if not (named and only) or case_or_device_land(row.get("src_package"), row.get("src_package_device")) != land:
            return False                                  # (a device package 'SC-59' under the group: not SOT-23)
        cells = [str(t or "").split(":")[-1] for t in (ln.get("footprint"), item["footprint"].get("kicad"))]   # (KiCad's
        for said in (*cells, ln.get("value"), ln.get("description"), item.get("description")):   # 'Package_TO_SOT_SMD:'
            named, only = SP.names_only(said, land)                                              # is a library, no package)
            if named and not only:
                return False                                  # the BOM (or a source's text) names another case
        st["tried"].append(f"kicad: {sym_ref}'s land {land} is the case of onsemi code {code} and of "
                           f"{row.get('src_package_from') or 'the part search'}'s case for {mpn} ({row.get('src_package')})")
        return True

    def order_code_agrees(self, st, item, ln, row, kind, mpn, sym_ref, chain, how):
        """MPN = a KiCad symbol's name + letters that order that very part (AP2112K-3.3TRG1), or the package KiCad draws it in
        (SN65HVD230DR), by what each maker's ordering table says of them (order_codes). Its name needs no look then; what is
        asked is what a part KiCad names in full is asked, and every line's own words (order_code_clash, on every run).
        A symbol with no land of its own (LM358, 74HC595) takes the one the letters name, when its footprint filters accept
        that or it is a gate's (KiCad's 74xx name only the DIP). A gate's pins are every maker's: there the letters may be
        another maker's than the one's whose sheet KiCad drew from, nowhere else."""
        from . import order_codes as OC
        from .resolve import _filter_hit
        lib, gate, wild = self.kicad(), sym_ref.split(":")[0] in LOGIC_LIBS, "x wildcards" in how
        head, code = OC.split(mpn, how)
        if not code or row.get("src_several") or wild and self._wild_other_pinout(lib, head, sym_ref, chain):
            return False
        props, land, theirs = K._props(chain or []), str(st.get("hint_fp") or "").split(":")[-1], st.get("sym_maker") or ""
        named = next((m for m in (ln.get("manufacturer"), row.get("src_manufacturer")) if RC._filled(m)), "")
        (maker, says), from_letters = OC.same_part(head, code) or ("", ""), ""
        if says and maker and theirs and not OC.made_by(maker, theirs) and not OC.every_makers(head):
            return False                           # (KiCad drew another maker's part of that name: Linear's LM329 for TI's)
        if not says:
            whose = OC.letters_of(norm_mpn(mpn), code)
            maker = whose or (named if gate else "") or theirs
            if wild or not gate and not P.same_maker(maker, theirs):
                return False
            if not land:
                nums = [int(n) for n, _ in chain_pins(chain, sym_ref) if str(n).isdigit()]
                land = from_letters = OC.land_of(maker, head, code, [n for n in lib.footprints if gate or _filter_hit(props.get("ki_fp_filters"), n)],
                                                 max(nums, default=0))
            if not OC.package_code(maker, head, code, land) or OC.anybodys(code) and not (
                    whose or OC.made_by(maker, named) or cell_names_land(ln.get("footprint") or "", land, kind)):
                return False                       # (a D or P with nothing of TI's round it: only when the line says TI, or that package)
            st["hint_fp"], says = st["hint_fp"] or lib.footprint(land) or "", f"the package {land}"
        st["order_code"] = {"symbol": sym_ref, "mpn": mpn, "code": code, "maker": maker, "land": from_letters,
                            "facts": _symbol_facts(sym_ref, props, mpn, row, head, says, land.replace("_", " "))}
        if any(order_code_clash(st, x, r) for x, r in ((ln, row), *(ln.get("other_lines") or ()))) and \
                self.variant_agrees(st, item, ln, row, kind, mpn, sym_ref, chain):
            del st["order_code"]                   # (its datasheet's own pin table names this part: nothing left to ask)
            return True
        st["tried"].append(f"kicad: {sym_ref} is {mpn} without '{code}', {maker + chr(39) + 's' if maker else 'the'} letters for "
                           f"{says}: the same part, no look at its name")
        return True

    def variant_agrees(self, st, item, ln, row, kind, mpn, sym_ref, chain):
        """MPN = a KiCad symbol's name + an ordering suffix (LM393DR, BAT54S-7-F, ATTINY85-20SU). The suffix may name
        another variant: another package, or the same package with other pins (MCP6L01R: supplies swapped). Released
        on that symbol with no person's look only when two sources independent of the name match confirm it:
          case   the part search found this exact MPN (one maker) and its case text names the symbol's own land, and
                 the BOM names no other package;
          pins   the symbol's named pins all agree, in one column of one table, with the pin table printed in this
                 MPN's datasheet (its text layer, ecadlib.pin_text; no model, no cost); for a discrete, instead, a
                 two-pin diode on a diode land (diode_land_numbering), or a suffix that is only a reel / lead-free /
                 gain-group code (discrete_ordering_code): the case still has to name the symbol's land.
        A symbol with no Footprint of its own (LM358) takes the land the case names when its footprint filters accept
        it (KiCad draws the symbol for that package); the pin table then decides.
        Anything else -> False (held for a look)."""
        from . import stdparts as SP, pin_text as PT, pin_sources as PS
        if row.get("src_several") or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return False
        land, case = str(st.get("hint_fp") or "").split(":")[-1], search_case(row)
        k = kind or ("D" if sym_ref.startswith(("Diode:", "LED:")) else None)   # a diode's package names (SOD-123)
        device = "" if not case else str(row.get("src_package_device") or "")
        unfiltered = False
        if not land and case:                     # a symbol with no land of its own (LM358): the land the case names,
            from .resolve import _filter_hit       # when KiCad draws this symbol for it (its footprint filters); one
            named = case_or_device_land(case, device, k)    # its filters leave out (74HC14: DIP only; SOIC-14 has the
            if named:                                       # same pins) only when the datasheet's own pin table agrees
                land = named
                unfiltered = not _filter_hit(K._props(chain or []).get("ki_fp_filters", ""), named)
        if not land or not case:
            return False
        cell = str(ln.get("footprint") or "").strip()
        if cell and case_land(cell, k) != land and not cell_names_land(cell, land, k):
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the BOM's footprint {cell!r} is not known to be its land "
                               f"{land} (still held for a look)")
            return False
        named = case_or_device_land(case, device, k)
        fits = named != land and (
            case_fits_land(case, device, land, self.kicad().footprints) or jedec_case_fits(case, device, land)
            or self.same_copper(named, land)
            or powerpak_so8_fits(case, device, land, chain_pins(chain, sym_ref))
            or no_centre_pad_land(mpn, case, device, land, chain_pins(chain, sym_ref), self.kicad().footprints))
        if not fits and named != land:
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the part search's case {case!r} does not name its land "
                               f"{land} alone (still held for a look)")
            return False
        if fits:
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the part search's case {case!r}" +
                               (f" and device package {device!r}" if device else "") + f" is the package of its land "
                               f"{land} (" + ("the JEDEC outline of that package" if jedec_case_fits(case, device, land)
                                              else "the same family, pin count and body") +
                               (f"; the land it names, {named}, is the same copper)" if named else ")"))
        try:
            sym = K.convert_symbol(chain, sym_ref.split(":")[-1], None, (), None, [])
            pins = [(pr[1].get("num"), pr[1].get("name")) for pr in sym["prims"] if pr[0] == "pin"]
        except Exception:
            return False
        sym_lib, said = sym_ref.split(":")[0], f"{row.get('src_package_from') or 'the part search'}'s case {case!r}"
        rest = rest_after_name(mpn, sym_ref.split(":")[-1])
        if diode_land_numbering(sym_lib, pins, land) and not unfiltered:
            st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {said} is its land {land}, and a two-pin diode "
                               f"has its cathode on pad 1 of every diode land (whatever '{rest}' orders)")
            return True
        if discrete_ordering_code(rest, sym_lib) and not unfiltered:
            st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {said} is its land {land}, and '{rest}' is only "
                               f"a reel / lead-free / gain-group ordering code (the same die and pins)")
            return True
        data, link = self.datasheet_pdf(item, ln, row, st, mpn)
        name = sym_ref.split(":")[-1]
        if runs_on(mpn, name):                            # PCA9306DP + 1: another type number in another package
            try:
                texts = PT.page_texts(data) if data else None
            except Exception:
                texts = None
            other = other_type_number(mpn, name, texts)
            if other:
                st["tried"].append(f"kicad: {sym_ref} for {mpn}: {other} (still held for a look)")
                return False
        v = few_named(PS.check_library(data, pins, part=mpn, package=package_texts(land, case, device)), pins)
        nocentre = bool(fits and NO_CENTRE_PAD.fullmatch(land))
        if nocentre:                                      # the series' land with no centre pad: no pad row in the table
            v = no_centre_pad_table(v, data)
        # rules 6 and 7 read each pin once: a De Morgan body style gives every pin of a NAND / NOR symbol twice
        # (convert_symbol). The checks of main above and below keep the symbol's own list. A check that breaks is
        # unchecked: the drawing route below still runs
        once = list(dict.fromkeys((str(n).strip(), str(nm or "").strip()) for n, nm in pins))
        gates = ""
        try:
            if not nocentre:                          # (that land is confirmed only by a whole agreeing table)
                gates = self.text_gate_pins(st, sym_ref, mpn, once, chain, data, v, package_texts(land, case, device)) \
                    if sym_lib in LOGIC_LIBS else ""
                if not gates and v["status"] == "unchecked" and not v.get("doubt") and data:
                    gates = self.eliminated_pin(st, sym_ref, mpn, once, chain, data, package_texts(land, case, device), v)
                if not gates and v["status"] == "unchecked" and sym_lib in LOGIC_LIBS and data:
                    gates = self.single_gate_pins(mpn, once, chain, data, package_texts(land, case, device))
        except Exception as e:
            gates = ""
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the text table's gate pin / elimination check failed "
                               f"({type(e).__name__}): unchecked")
        if gates:
            st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {said} is its land {land}" +
                               (" (a package its footprint filters leave out)" if unfiltered else "") +
                               f", and {gates} of {link}")
            return True
        if v["status"] != "agreed":
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: the datasheet's pin table did not confirm it ({v.get('why')})")
            # no pin table in the text layer (a drawn pinout, a table with no numbers): the pinout DRAWING, read from
            # pictures and judged in code (ecadlib.pin_drawing), as a datasheet read's symbol is. Never after a doubt
            # (names printed with other numbers) or a disagreement: those stay with a person.
            d = None
            if v["status"] == "unchecked" and not v.get("doubt") and data and not nocentre:
                named = self.write_maker_names(st, sym_ref, mpn, once, sym, data, package_texts(land, case, device))
                if named:
                    st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {said} is its land {land}" +
                                       (" (a package its footprint filters leave out)" if unfiltered else "") +
                                       f", and as the maker names them its {len(once)} pins agree: {named} of {link}")
                    return True
            if v["status"] == "unchecked" and not v.get("doubt") and data:
                logic = logic_pins(chain) if sym_lib in LOGIC_LIBS else None
                d = self.drawn_kicad_pins(st, item, row, mpn, pins, data, (land, case, device),
                                          **({"logic": logic} if logic else {}))
            if not d or d.get("status") != "agreed":
                if d and d.get("why") and d.get("status") in ("disagreed", "waiting", "unchecked"):
                    st["tried"].append(f"kicad: {sym_ref} for {mpn}: pinout drawing: {d['status']}: {d['why']}")
                return False
            st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {said} is its land {land}" +
                               (" (a package its footprint filters leave out)" if unfiltered else "") +
                               f", and {d['why']}, read from pictures of PDF page{'s' if len(d.get('pages') or ()) > 1 else ''} "
                               f"{', '.join(map(str, d.get('pages') or ()))} of {link}")
            return True
        st["tried"].append(f"kicad: {sym_ref} for {mpn} confirmed: {row.get('src_package_from') or 'the part search'}'s "
                           f"case {case!r} is its land {land}" + (" (a package its footprint filters leave out)"
                                                                  if unfiltered else "") +
                           f", and its {v['pins']} pins agree with the {v.get('where', 'pin table')} on page {v['page']} "
                           f"of {link}")
        return True

    def write_maker_names(self, st, sym_ref, mpn, pins, sym, data, packages):
        """A symbol whose names are KiCad's own words for the maker's pins (ecadlib.maker_names: ULN2003A's I1 for TI's 1B):
        the maker's names, proved by the datasheet's pin table and its pinout drawing, are written on this part's symbol.
        KiCad's active-low bars stay: a symbol that differs in nothing else is right as it is. -> the words that say so, or
        '' (not proved; the symbol stays as KiCad has it)."""
        from . import maker_names as MN
        try:
            types = {str(pr[1].get("num")): pr[1].get("type") for pr in sym["prims"] if pr[0] == "pin"}
            if sym.get("parts", 1) > 1 or any(sym.get("prim_modes") or []):
                return ""                                 # (gates of a multi-part symbol: which pin is which gate's is drawn)
            names, why = MN.maker_names(data, pins, types, mpn, packages)
        except Exception as e:                            # a check that breaks proves nothing
            names, why = {}, f"the check failed: {type(e).__name__}: {str(e)[:80]}"
        was = {str(n).strip(): str(nm or "").strip() for n, nm in pins}
        write = {n: nm for n, nm in names.items() if nm != was.get(n)}
        if not names or write and not self.write_pin_names(st, write):
            why = "the names do not fit the drawn symbol, or it is shared" if names else why
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: not named as the maker names it ({why})")
            return ""
        return why

    def write_pin_names(self, st, names):
        """Write other names on pins of the part's own symbol ({number: name}); the record keeps them, so that the KiCad
        export takes this symbol and not KiCad's (kicad_export.load_symbol). -> done?"""
        rec = st.get("symbol") or {}
        path = str(self.out / rec["file"]) if rec.get("file") else ""
        sym = self.syms.get(path)
        if not sym or rec.get("by") != st["name"] or rec.get("chosen") or st.get("kind") in SHARED_KINDS:
            return False
        prims = [(pr[0], dict(pr[1], name=names[str(pr[1].get("num"))]), *pr[2:])
                 if pr[0] == "pin" and str(pr[1].get("num")) in names else pr for pr in sym["prims"]]
        new = dict(sym, prims=prims)
        if SL.text_problems(new) and not SL.text_problems(sym):
            return False
        AL.write_schlib(path, [new])
        self.syms[path] = new
        rec["pin_names"] = dict(names)
        rec.setdefault("notes", []).append(f"{len(names)} pins named as the maker's datasheet names them, not as KiCad does")
        return True

    def text_gate_pins(self, st, sym_ref, mpn, pins, chain, data, v, packages=()):
        """K1 LOGIC-TEXT: a KiCad logic symbol whose named pins (VCC, GND) alone agreed with a pin table in the PDF's
        text layer (few_named: 'named_only'): its unnamed gate pins from that table's own rows and column
        (table_gate_pins). Only a one-page text table with no other column for these pins (check's 'pin table'; not
        a drawing, not a table over two pages, not a column picked by its package heading), and never after a verdict
        that carries a doubt. The names it fills are then checked by main's own check (pin_text.check, with the part
        number and packages: this land, case and device) on the PDF's OTHER pages, their text tables and pinout
        drawings: one there that prints these gate labels with other numbers (another package's table in another
        order, which that page's table does not show) is a disagreement or a doubt, and refuses, as an error in that
        check does. -> the confirming words, or ''
        (a tried line says why when the table was read and refused)."""
        from . import pin_text as PT
        got = (v or {}).get("named_only") or {}
        if (v or {}).get("status") != "unchecked" or (v or {}).get("doubt") or got.get("where") != "pin table" \
                or not data or not isinstance(got.get("page"), int):
            return ""
        try:
            texts = PT.page_texts(data)
            text = texts.get(got["page"])
        except Exception:
            return ""
        try:
            out, why = table_gate_pins(text, pins, logic_pins(chain), int(got.get("column") or 0))
        except Exception as e:                     # a check that breaks confirms nothing
            out, why = None, f"the check failed: {type(e).__name__}"
        if not out:
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: its gate pins are not read from page {got['page']}'s pin "
                               f"table ({why})")
            return ""
        try:                                       # main's check of the filled names on the other pages (their tables
            others = {pg: t for pg, t in texts.items() if pg != got["page"]}            # and pinout drawings)
            figs = [(pg, t) for pg, t in PT.page_figures(data) if pg != got["page"]] if others else []
            w = PT.check(others, out, figures=figs, part=mpn, package=packages or ()) if others else \
                {"status": "unchecked"}
        except Exception as e:                     # (a check that breaks is a doubt: no confirmation)
            w = {"status": "unchecked", "doubt": True, "why": f"the check failed: {type(e).__name__}"}
        if w.get("status") == "disagreed" or w.get("doubt"):
            st["tried"].append(f"kicad: {sym_ref} for {mpn}: its gate pins, named from page {got['page']}'s table, are "
                               f"printed otherwise on another page ({w.get('why') or w.get('status')}): not confirmed")
            return ""
        filled = [f"{nm}={n}" for (n, nm), (_, old) in zip(out, pins) if not str(old or "").strip() and nm]
        named = sum(1 for _, nm in pins if str(nm or "").strip() and not PT.NC.match(str(nm).strip()))
        return (f"its {named} named pins agree with the pin table on page {got['page']}, and its "
                f"{len(filled)} unnamed gate pins take that table's own rows in the same column ({', '.join(filled)}): "
                f"each output its gate's Y, each input an A / B of the same gate, page {got['page']}")

    def single_gate_pins(self, mpn, pins, chain, data, packages):
        """A logic part with ONE gate (74LVC1G04, 74LVC1G08), its gate pins drawn without names: what they are called
        follows from the gate alone: the output Y, the one input A, two inputs A and B (either way round: the same
        gate). The maker's own table must then agree with every pin of the symbol so named, in this package's column,
        as for any symbol with names (pin_sources.check_library). For the tables whose columns are packages ('TSSOP5, SC-74A,
        XSON5 and X2SON5 | XSON6 | X2SON4', Nexperia), where VCC and GND alone do not tell the columns apart. Only plain
        gates (single_gate_names). -> the confirming words, or ''."""
        from . import pin_sources as PS
        for names in single_gate_names(pins, logic_pins(chain)):
            w = PS.check_library(data, names, part=mpn, package=packages)
            if w.get("status") == "agreed":
                gate = ", ".join(f"{nm}={n}" for (n, nm), (_, old) in zip(names, pins) if not old)
                return (f"its pins, the unnamed ones called as the gate has them ({gate}), all agree with the "
                        f"{w.get('where', 'pin table')} on page {w['page']}")
        return ""

    def eliminated_pin(self, st, sym_ref, mpn, pins, chain, data, packages, v):
        """K1 ELIMINATION: the pin check found a table that names all of the symbol's pins but one ('names 15 of 16
        pins'): each supply pin (KiCad type power_in) is tried as the one left, with the others checked alone
        (pin_sources.check_library: a plain one-page 'pin table', every other pin agreeing, no doubt) and the left one taken
        by elimination (one_left_by_elimination). Exactly one supply pin may come out so. Never when the next page's
        first lines say a table is continued there ('Pin Functions (continued)'): its rows there, which may print the
        number left, are not read. -> the confirming words, or '' (a tried line says why when a table was read and
        refused)."""
        from . import pin_text as PT, pin_sources as PS
        m = re.search(r"names (\d+) of (\d+) pins", str((v or {}).get("why") or ""))
        if not m or int(m.group(1)) + 1 != int(m.group(2)) or int(m.group(2)) != len(pins or ()):
            return ""
        types = {n: t for n, (_, t, _) in logic_pins(chain).items()}
        found, why, texts = [], [], None
        for n, nm in pins:
            if types.get(str(n)) != "power_in" or not str(nm or "").strip():
                continue
            rest = [p for p in pins if p != (n, nm)]
            try:
                w = PS.check_library(data, rest, part=mpn, package=packages)
                if w.get("status") != "agreed" or w.get("where") != "pin table" or w.get("pins") != len(rest) \
                        or not isinstance(w.get("page"), int):
                    continue
                texts = texts if texts is not None else PT.page_texts(data)
            except Exception:
                continue
            try:
                nxt = "\n".join(str(texts.get(w["page"] + 1) or "").splitlines()[:12])
                if CONTINUED.search(nxt):          # the table goes on over the page: its rows there are not read
                    got, how = None, f"page {w['page'] + 1} continues a table: its rows are not read"
                else:
                    got, how = one_left_by_elimination(texts.get(w["page"]), pins, (n, nm), int(w.get("column") or 0),
                                                       types)
            except Exception as e:                 # a check that breaks confirms nothing
                got, how = None, f"the check failed: {type(e).__name__}"
            (found if got else why).append((w, how))
        if len(found) != 1:
            if why or found:
                st["tried"].append(f"kicad: {sym_ref} for {mpn}: no one pin is left by elimination (" +
                                   (f"{len(found)} supply pins would be" if found else why[0][1]) + ")")
            return ""
        w, how = found[0]
        return (f"its other {w['pins']} pins agree with the pin table on page {w['page']} (column {w['column'] + 1}), "
                f"and {how}, page {w['page']}")

    def drawn_kicad_pins(self, st, item, row, mpn, pins, data, packages, logic=None):
        """The pinout drawing's verdict (ecadlib.pin_drawing) on a KiCad symbol matched by name + ordering suffix,
        when the datasheet's text layer has no pin table that names its pins: the same second read of the pinout
        pages' pictures and the same code checks a datasheet read's symbol gets. Only with the datasheet source on
        (it is that source's reader, key or assistant, cost cap and cache); -> verdict dict, or None when not asked."""
        from . import pin_drawing as PD
        if "datasheet" not in (self.sources or ()):
            return None
        try:
            if self.reader is None:
                self.reader = D.Reader(self.out, Path(self._kicad_args[0] or self.out / "cache").parent, self.api_key,
                                       self.rules, self.http)
            if getattr(self.reader, "estimate_only", False):
                return None
            job = {"data": data, "part": mpn, "name": item["name"]}
            res = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins], "logic": logic}}
            text = " ".join(str(x or "") for x in (row.get("src_description"),
                                                   (st.get("found", {}).get("description") or ("",))[0]))
            v = PD.confirm(self.reader, job, res, PD.kind_of(text), [str(p or "") for p in packages])
            if (v or {}).get("status") == "agreed" and v.get("how") != "printed":
                # a library symbol is confirmed only by numbers the drawing prints, never by numbers worked out
                # from the outline (a discrete's drawing skips the text-layer checks an IC's gets)
                return {"status": "unchecked", "why": "the drawing prints no pin numbers of its own"}
            return v
        except D.AssistantPending as e:
            return {"status": "waiting", "why": str(e)}
        except Exception as e:                         # a check that breaks never releases a part: it stays held
            return {"status": "unchecked", "why": f"the pinout drawing check failed ({type(e).__name__}: {str(e)[:120]})"}

    def same_copper(self, a, b):
        """Two KiCad land names (table names) are the same land: the same pads within lands_agree's tolerances (KiCad's
        SOT-23-6 and TSOT-23-6, MSOP-10 and TSSOP-10 3x3 mm). Either unknown or unreadable: False."""
        if not a or not b:
            return False
        try:
            lib = self.kicad()
            ra, rb = lib.footprint(a), lib.footprint(b)
            return bool(ra and rb) and lands_agree(K.load_footprint(ra, self.http)[0], K.load_footprint(rb, self.http)[0])[0]
        except Exception:
            return False

    def measured_land(self, st, lib, ln, row, kind, item=None):
        """KiCad's generic land for the measurements the part search gives (ecadlib.search_land: an SMD can's diameter,
        base and height; a crystal's pads and body; a plain header's row, positions and pitch) -> 'Lib:Name' or None.
        Only when the BOM names no footprint and no symbol's Footprint property does. Where the measurements fit more
        than one KiCad land (a can's height is in the name), every one of them must be the same copper (lands_agree):
        then what the measurements leave open cannot change the land, and no person needs to compare it."""
        from . import search_land as SL
        if str(ln.get("footprint") or "").strip() or st.get("hint_fp") or not row.get("src_dims"):
            return None
        got, why = SL.land(row.get("src_dims"), kind, row.get("src_description"), lib.footprints,
                           several=bool(row.get("src_several")))
        if not got:
            if why:
                st["tried"].append(f"kicad: {why}")
            return None
        if got["rule"] == "header2":               # two rows: which way it is numbered only its datasheet tells
            from . import pin_text as PT
            data, link = self.datasheet_pdf(item, ln, row, st, _par(item).get("Manufacturer Part Number", ""))
            try:
                across = bool(data) and SL.odd_even(PT.glyph_runs(data), got["positions"])
            except Exception:
                across = False
            if not across:
                st["tried"].append(f"kicad: {got['why']}: " + ("its datasheet does not show pins 1 and 2 across the rows"
                                   if data else "no datasheet to tell how its pins are numbered") + ": no land chosen")
                return None
            st["odd_even"] = got["pick"]               # (land_symbol: KiCad's odd / even symbol, for this land only)
        ref = lib.footprint(got["pick"])
        try:
            mine = K.load_footprint(ref, self.http)[0]
            for other in got["same"]:
                same, how = lands_agree(mine, K.load_footprint(lib.footprint(other), self.http)[0])
                if not same:
                    st["tried"].append(f"kicad: {got['why']}: KiCad's lands {got['pick']} and {other} both fit and "
                                       f"are not the same land ({how}); not chosen between")
                    return None
        except Exception as e:
            st["tried"].append(f"kicad: {got['why']}: KiCad's land could not be read ({type(e).__name__})")
            return None
        st["tried"].append(f"kicad: {row.get('src_dims_from') or 'the part search'} measures {got['why']}: KiCad's "
                           f"generic land for exactly that is {got['pick']}" +
                           (f" (the {len(got['same'])} other KiCad lands that fit are the same copper)" if got["same"] else ""))
        return ref

    def series_land_agrees(self, st, res, job):
        """A footprint built from this read's own numbers whose cross-check found no independent source (only your
        assistant's own second read, self-checked since 2026-12-01; or nothing): a KiCad land found without the read
        (KiCadLibrary.series_lands: the series the MPN and maker name; searched_land: the land
        the part search's device package names) that is the same land as the one built, every pad's number, place and
        size (lands_agree), is that independent source -> res with the agreement in its cross-check
        (series_land_check), else res unchanged. The footprint stays the one built from the read. Since 2026-12-09 the
        series' lands of every library count (KiCadLibrary.named_series_lands), and only when EVERY land the series
        name finds is the read's land: a series name does not say which variant KiCad drew."""
        fp = st.get("footprint") or {}
        cc = res.get("cross_check")
        if not str(fp.get("source") or "").startswith("datasheet:") or not fp.get("kicad_mod") or \
                not cc or cc.get("status") not in ("self-checked", "unchecked"):
            return res
        maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0]
        kind = " ".join(str(x or "") for x in (job.get("search_description"),
                                               (st.get("found", {}).get("description") or ("",))[0]))
        texts = {}

        def series_word(word, ref):                   # the part's own PDF and KiCad's land both print '<word> series'
            from . import pin_text as PT
            if "pdf" not in texts:
                texts["pdf"] = "\n".join(PT.page_texts(job.get("data")).values()) if job.get("data") else ""
            descr = re.search(r'\(descr "([^"]*)"', K.load_footprint(ref, self.http)[0])
            return bool(descr) and all(printed_series(t, word) for t in (texts["pdf"], descr.group(1)))
        try:
            series = self.kicad().series_lands(job.get("part"), maker, kind, series_word)
            named = searched_land(st.get("search_case"), st.get("search_device"))
            size = None if series or named else crystal_size_land(job.get("part"), (res.get("spec") or {}).get("pin_count"))
            if size:                                  # (the part's own PDF must call it a crystal, in its text)
                from . import pin_text as PT
                pdf = "\n".join(PT.page_texts(job.get("data")).values()) if job.get("data") else ""
                size = size if CRYSTAL_SHEET.search(pdf) else None
            refs = series + ([named] if named and named not in series else []) + ([size] if size else [])
            if not refs:
                return res
            built = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
            lands = [(r, K.load_footprint(r, self.http)[0], "the part search's device package" if r == named else
                      "the crystal size code in the part number" if r == size else "named after the MPN's series")
                     for r in refs]
        except Exception as e:
            st["tried"].append(f"kicad: the series land check could not be made ({type(e).__name__})")
            return res
        groups = read_joins(res)
        odd = [r for r, text, _ in lands if r in series and not read_land_agrees(built, text, groups)[0]]
        if odd and len(series) > 1:                   # the series' lands are not all the read's: none of them checks it
            st["tried"].append(f"kicad: the series' lands {', '.join(series)} are not all the read's land "
                               f"({', '.join(odd)} differs): no check by the series name")
            lands = [x for x in lands if x[0] not in series]
            refs = [r for r in refs if r not in series]
            if not lands:
                return res
        got = series_land_check(cc, built, lands, groups)
        if not got:
            st["tried"].append(f"kicad: {', '.join(refs)} is not the read's land: no independent check of it")
            return res
        new, ref, how = got
        old = f"cross-check: {CC.summary_line(cc)}"
        res = dict(res, cross_check=new, needs_review=[r for r in res.get("needs_review") or () if r != old])
        st["cross_check"] = cross_check_state(new)
        st["tried"].append(f"cross-check: the read's land is {new['checks'][-1]['against']} ({how}): an independent "
                           "source agrees")
        return res

    def kicad_land_confirmed(self, st, res, data=None):
        """A KiCad footprint chosen by name (named after the MPN or its series) waits for a person to compare it with
        the datasheet's land. When this datasheet read gave the maker's land (land or pad table; not IPC pads from the
        body) and it is the same land (lands_agree), that is the comparison: the hold is lifted and the check said."""
        fp = st.get("footprint") or {}
        waits = [v for v in st["verify"] if re.match(r"footprint \S+ chosen by (footprint named|shortest)", v)]
        if not waits or not str(fp.get("source") or "").startswith("kicad:") or not fp.get("kicad_mod"):
            return False
        spec = res.get("spec") or {}
        if not (spec.get("land") or spec.get("pad_table")):
            return False                               # pads from the body by IPC: not the maker's land, no check
        if any(unsure_read(r) for r in res.get("needs_review") or ()):
            return False                               # the PDF or its drawing may not be this part's: no check
        try:
            mine, _ = F.build(spec, RU.density_for(spec, self.rules))
            theirs = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
        except Exception:
            return False
        if fp["source"].startswith("kicad:Connector_Audio:Jack_") and str((st.get("symbol") or {}).get("source") or "").startswith("datasheet:"):
            pins = [(q.get("num"), q.get("name")) for q in (res.get("symbol") or {}).get("pins") or ()]
            try:
                numbers, how = jack_numbers(mine, theirs, pins, "\n".join(pdfium_texts(data)) if data else "")
            except Exception as e:                     # noqa: BLE001 -- no text layer: the pads stay lettered, held
                numbers, how = None, f"the check could not run ({type(e).__name__})"
            if numbers:
                text = re.sub(r'(\(pad\s+)"?([A-Z]+)"?(?=\s)', lambda m: f'{m[1]}"{numbers.get(m[2], m[2])}"', theirs)
                key = next((k for k, r in self.written.items() if r is fp), None)
                if key and fp.get("by") == st["name"] and str(key).casefold() not in getattr(self, "shared_fp", set()):
                    self.written.pop(key)              # (this part's own file is written again; one another part shares stays)
                self.put_fp(st, text, fp["name"], fp["source"], self.http)
                for v in waits:
                    st["verify"].remove(v)
                st["tried"].append(f"{fp['source']} confirmed against the datasheet's own land: every pad lies at the contact "
                                   f"the maker's table names, and its pads take the maker's numbers ({how})")
                return True
            st["tried"].append(f"{fp['source']}: its pads are lettered, and are not joined to the maker's numbers: {how}")
        same, how = lands_agree(mine, theirs)
        if not same:
            st["tried"].append(f"datasheet land vs {fp['source']}: {how} (still held for a look)")
            return False
        for v in waits:
            st["verify"].remove(v)
        st["tried"].append(f"{fp['source']} confirmed against the datasheet's own land: {how}")
        return True

    def crystal_by_its_land(self, st, res, job):
        """A four-pad crystal whose sheet prints its pads' roles in a sentence ('Pin 2 and 3 are not connected', the crystal
        then between 1 and 4: ABS25) and its pad numbers only in drawings -> the reason its symbol is right, or None. Two
        things must be the read's, each from elsewhere than the read: the role of every pad (pin_sources._crystal, the PDF's
        text), and the number at every place of the land: KiCad's own land, which the part is built on, has the maker's pads
        with the same numbers, turned if need be, never mirrored (lands_agree on the read's own pad table: a land read as sizes only has our numbers). A view from
        below, or two pads exchanged, in one read or in every one, is another land."""
        from . import pin_sources as PS
        fp, spec = st.get("footprint") or {}, res.get("spec") or {}
        pins = [(str(q.get("num")), str(q.get("name") or "")) for q in (res.get("symbol") or {}).get("pins") or ()]
        if len(pins) != 4 or not str(fp.get("source") or "").startswith("kicad:Crystal:") or not fp.get("kicad_mod") or \
                not spec.get("pad_table") or not job.get("data") or \
                any(unsure_read(r) for r in res.get("needs_review") or ()):
            return None
        try:
            v = PS._crystal(job["data"], pins, job.get("search_description"), compared=True)
            if not v or v["status"] != "agreed" or PS.scanned(job["data"], [v["page"]]):
                return None
            mine, _ = F.build(spec, RU.density_for(spec, self.rules))
            same, how = lands_agree(mine, (self.out / fp["kicad_mod"]).read_text(encoding="utf-8"))
        except Exception:                              # noqa: BLE001 -- a check that breaks confirms nothing
            return None
        return f"each pad's role is what PDF page {v['page']} says ({v['where']}), and {fp['source']} numbers the same pads " \
               f"as the maker's land does ({how})" if same else None

    def kicad_land_adopted(self, st, res, job, fp_name, sym_name):
        """A through-hole part with no footprint yet, whose datasheet read gives a pad table: KiCad's own land for this
        very part, found without the read (KiCadLibrary.maker_lands: the MPN and the maker; type_lands: the type name
        the PDF's text layer prints beside the order number), is used in place of pads built from the read when the
        read's pad table is that land (holes_agree: every pad's number and place, every hole's size, the housing's
        place and size) -> True when it was put. A datasheet prints a drilling plan, not copper: the ring is KiCad's,
        and nothing of the read's own numbers is built, so what the read says of its pad copper holds nothing. The
        land is never looked up by the name the read gave its package. Nothing is put when the read may not be this
        part's (UNSURE_READ), when the read is not sure of its own holes, pitch or housing (_read_doubt: a value with
        no source, pages cited that were not sent, the pitch in doubt, a value its datasheet prints otherwise, the
        hole, pitch or housing not found: its holes are then no evidence; a note of its symbol's, or its
        cross-check's summary of what another source agreed with, is none of them),
        when no land or more than one fits, when the land's name gives another pitch than the read (PITCH_TOL; its
        holes are compared by holes_agree), when the land of a longer type than the one printed fits as well and the
        type's cell may wrap before its last part (KiCadLibrary.longer_types; type_lands' cut), or when no symbol would
        stand on the land (the land's own generic symbol, stdparts.mechanical_symbol: a single-row connector's
        Conn_01xNN; else the read's pins, which keep their own check)."""
        from . import stdparts as SP
        spec = res.get("spec") or {}
        if st["footprint"] or not spec.get("pad_table") or \
                any(UNSURE_READ.search(str(r)) and HL.code_of(r) != "ds.pins_doubted" for r in res.get("needs_review") or ()):
            return False                               # (which hole is pin 1: KiCad's land says it, and its symbol only counts)
        maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0]
        part = str(job.get("mpn") or job.get("part") or "")
        try:
            lib = self.kicad()
            refs = [(r, "named after the MPN's type") for r in lib.maker_lands(part, maker)]
            lines = order_lines(job.get("data"), part) if maker and not refs else []
            cuts = set()
            typed = lib.type_lands(lines, maker, cut=cuts)
            refs += [(r, f"named after the type the datasheet prints beside the order number {part}") for r in typed]
            longer = list(dict.fromkeys(o for r in typed if r in cuts for o in lib.longer_types(r, maker)
                                        if o not in typed))
        except Exception as e:
            st["tried"].append(f"kicad: no land looked up for the read's pad table ({type(e).__name__})")
            return False
        if not refs:
            return False
        names = ", ".join(r for r, _ in refs)
        try:
            lands = [(r, why, K.load_footprint(r, self.http)[0]) for r, why in refs]
            lands = [x for x in lands if any(q[5] for q in _land_parts(x[2])[0])]
            if not lands:                              # a surface land: its copper is the read's to give, and the land
                return False                           # the read builds is compared with it (series_land_agrees)
            mine, _ = F.build(spec, RU.density_for(spec, self.rules))
        except Exception as e:
            st["tried"].append(f"kicad: {names} is named after this part, but it could not be compared with the "
                               f"datasheet read's pad table ({type(e).__name__}: {str(e)[:120]})")
            return False
        doubt = _read_doubt(res)                       # review 2026-12-09 F2, review 2 N3: the read's holes are
        if doubt:                                      # the only evidence that the land is the part's
            st["tried"].append(f"kicad: {names} is named after this part, but the datasheet read is not sure of its "
                               f"own values ({doubt[:160]}), so its holes do not confirm the land: not used")
            return False
        try:                                           # the pitch the read gives (its holes' own: holes_agree)
            pitch = F.dim(spec.get("pitch"))[1] if spec.get("pitch") is not None else None
            pitch = float(pitch) if pitch is not None and float(pitch) > 0 else None
        except (TypeError, ValueError, KeyError, IndexError):
            pitch = None

        def agree(ref, text):                          # the read's holes and housing, and the pitch the land's name
            same, how = holes_agree(mine, text)        # gives (P5.00mm, Pitch5.08mm, P2.29x1.90mm)
            named = list(dict.fromkeys(float(p) for g in re.findall(
                r"(?:^|_)P(?:itch)?(\d+(?:\.\d+)?)(?:x(\d+(?:\.\d+)?))?mm(?=_|$)", ref.split(":", 1)[-1]) for p in g if p))
            if same and pitch and named and all(abs(pitch - p) > PITCH_TOL + 1e-9 for p in named):
                same, how = False, (f"its name gives a {'/'.join(f'{p:g}' for p in named)} mm pitch, the read "
                                    f"{pitch:g} mm: another pitch")
            return same, how
        fits, said = [], []
        for ref, why, text in lands:
            same, how = agree(ref, text)
            (fits if same else said).append((ref, why, text, how))
        if len(fits) != 1:
            st["tried"].append(f"kicad: {names} is named after this part, but " + (
                "more than one of them is the read's land: not chosen between" if fits else
                "the datasheet read's pad table is not that land (" + "; ".join(f"{r}: {h}" for r, _, _, h in said)[:300]
                + "): not used"))
            return False
        try:                                           # a longer type KiCad has a land for: the type's cell may wrap
            cut = [r for r in longer if agree(r, K.load_footprint(r, self.http)[0])[0]]   # before its last part
        except Exception as e:
            st["tried"].append(f"kicad: {names} is named after this part, but KiCad's lands for the longer types "
                               f"{', '.join(longer)} could not be read to tell them apart ({type(e).__name__}): not used")
            return False
        if cut:
            st["tried"].append(f"kicad: {names} is named after this part, but KiCad's land {cut[0]} for a longer type "
                               "is the read's land as well, and the type's cell may wrap before its last part: not "
                               "chosen between")
            return False
        ref, why, text, how = fits[0]
        try:
            pads = {str(p["number"]) for p in sexpr.pads(sexpr.parse(text))
                    if str(p["number"]).strip() and p["type"] != "np_thru_hole"}
        except Exception:
            return False
        mpn = str(job.get("mpn") or "")
        key, sym_how = (None, "") if st["symbol"] else SP.mechanical_symbol(
            f"kicad:{ref}", job.get("designator"), pads, " ".join(str(x or "") for x in (job.get("search_description"), mpn)))
        if not st["symbol"] and not key and not (res.get("symbol") or {}).get("pins"):
            st["tried"].append(f"kicad: {ref} is the read's land ({how}), but the read gives no pin list and the land "
                               f"has no generic symbol ({sym_how}): not used")
            return False
        self.put_fp(st, text, fp_name, f"kicad:{ref}", self.http)
        st["tried"].append(f"kicad: footprint {ref} ({why}): the datasheet read's pad table is this land ({how}), so "
                           "KiCad's land is used and no pad is built from the read's numbers")
        if key:
            stext, name = SP.symbol_text(key, mpn)
            self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(stext), name)], sym_name, fp_name, f"standard:{name}",
                               [("MPN", mpn)] if mpn else [])
            st["tried"].append(f"standard: symbol {name} ({sym_how}, pads match)")
        return True

    def pinout_agrees(self, st, item, ln, row, mpn, text, name):
        """A family-table pinout (SOT-23 regulators, transistors: makers differ) confirmed by this MPN's datasheet: its
        named pins all agree, in one column of one table, with the PDF's text layer (ecadlib.pin_text) -> True."""
        from . import pin_drawing as PD, pin_sources as PS, stdparts as SP
        try:
            sym = K.convert_symbol([K._find_symbol(sexpr.parse(text), name)], name, None, (), None, [])
            pins = [(pr[1].get("num"), pr[1].get("name")) for pr in sym["prims"] if pr[0] == "pin"]
        except Exception:
            return False
        data, link = self.datasheet_pdf(item, ln, row, st, mpn)
        case = search_case(row)
        packages = package_texts((st.get("footprint") or {}).get("source"), case, row.get("src_package_device") if case else "")
        v = few_named(PS.check_library(data, pins, part=mpn, package=packages), pins)
        if data and v["status"] == "unchecked" and not v.get("doubt") and norm_mpn(row.get("src_mpn") or "") == norm_mpn(mpn or "") \
                and not row.get("src_several"):     # no pin table: the letters on the outline, where the text places them
            what = SP.transistor_type(row.get("src_description"))
            land = str((st.get("footprint") or {}).get("source") or "").split(":")[-1]
            try:
                got = self.letters_drawn(data, what, mpn, land, []) if what else None
            except Exception:                         # noqa: BLE001 -- a check that breaks confirms nothing
                got = None
            if got and [(str(n), PD.role(x)) for n, x in sorted(pins, key=lambda p: str(p[0]))] == list(zip("123", got[0])):
                st["tried"].append(f"standard: pinout {name} for {mpn} confirmed: pins 1, 2, 3 are {', '.join(got[0])}: "
                                   f"{got[2]} on page {got[1]} of {link}, which is this package's usual order")
                return True
        if v["status"] != "agreed":
            if data:                             # (no PDF: nothing was compared, nothing to say)
                st["tried"].append(f"standard: pinout {name} for {mpn}: its PDF pin table did not confirm it "
                                   f"({v.get('why')})")
            return False
        st["tried"].append(f"standard: pinout {name} for {mpn} confirmed: its {v['pins']} pins agree with the "
                           f"{v.get('where', 'pin table')} on page {v['page']} of {link}")
        return True

    def plain_symbol(self, st, res, job, got):
        """numbered_only for the symbol this read built, on the land the part was given, with the text layer of the PDF
        read -> the reason, or None (no symbol built, no land file, not a plain connector's numbers-only symbol, a PDF
        that names the contacts or has no text layer, or the check broke: then a tried line says so)."""
        if "symbol" not in (got or ()) or not st.get("footprint"):
            return None
        from . import pin_text as PT
        try:
            pads = self.pad_numbers(st)
            if pads is None:
                return None
            pins = [(q.get("num"), q.get("name")) for q in (res.get("symbol") or {}).get("pins") or ()]
            desc = " ".join(str(x or "") for x in (job.get("search_description"),
                                                   (st.get("found", {}).get("description") or ("",))[0]))
            texts = PT.page_texts(job.get("data")) if job.get("data") else None
            return numbered_only(pins, pads, desc, st.get("folder"), (st.get("footprint") or {}).get("source"), texts)
        except Exception as e:                        # a check that breaks confirms nothing, and says so
            st.setdefault("tried", []).append(f"plain connector symbol: the check could not run ({type(e).__name__}): "
                                              "not confirmed by it")
            return None

    def land_symbol(self, st, fp_src, pads, designator, desc):
        """KiCad's own generic symbol for one of KiCad's own lands -> ('Lib:Name', chain, why) or None. Four cases, all
        with nothing left to choose: a USB / HDMI connector, whose land's pads carry the standard's contact names (A1 ..
        B12, S1): the one symbol named like the land whose footprint filter names it and whose pins are exactly those
        pads; a memory card socket on a Connector_Card land (microSD_HC_Molex_47219-2001): the one card symbol of
        KiCad's Connector library (CARD_SYMBOL) whose footprint filter names the land and whose pins are exactly its
        pads (Micro_SD_Card, not the detect-switch variants with pads 9 and 10), and only one with the card's own
        contacts and the shield (card_extra_pin: a detect, protect or switch pin waits for the part's PDF), and never for
        a part not listed as that card's socket (other_card: a SIM socket on a microSD land the BOM names wrongly); a coaxial
        connector (U.FL, SMA, MMCX) on a land with pads 1 and 2: KiCad's Conn_Coaxial when its filter names the land
        (KiCad numbers the centre conductor 1 and the shield 2 on both); and a one-contact (SPST) switch on a land with
        pads 1 and 2: KiCad's SW_Push, either way round."""
        parts = str(fp_src or "").split(":")
        if len(parts) != 3 or parts[0] != "kicad" or not pads:
            return None
        refs = {m for m in re.findall(r"([A-Za-z]+)\d", str(designator or "").upper())}
        hits = []
        if parts[1] in STANDARD_CONTACTS and refs and refs <= {"J", "P", "X", "CN", "CON", "USB"}:
            names = [n for n, libs in self.kicad().symbols.items() if "Connector" in libs]
            cands, why = [f"Connector:{n}" for n in land_symbol_names(parts[2], names)[:12]], \
                "KiCad's symbol for this land: its footprint filter names it and its pins are exactly the land's pads"
        elif parts[1] == "Connector_Coaxial" and set(pads) == {"1", "2"} and refs and refs <= {"J", "P", "X", "CN", "CON"}:
            cands, why = ["Connector:Conn_Coaxial"], \
                "KiCad's coaxial connector symbol: its footprint filter names this land and its pins (1 centre conductor, 2 shield) are exactly the land's pads"
        elif parts[1] == "Connector_Card" and refs and refs <= {"J", "P", "X", "CN", "CON"}:
            cands = [f"Connector:{n}" for n, libs in sorted(self.kicad().symbols.items())
                     if "Connector" in libs and CARD_SYMBOL.search(n) and not other_card(desc, n)]
            why = "KiCad's card socket symbol for this land: its footprint filter names it and its pins are exactly " \
                  "the land's pads, the only card symbol that is so, with the card's contacts and the shield only"
        elif parts[1].startswith("Button_Switch") and set(pads) == {"1", "2"} and refs and refs <= {"SW", "S", "BTN", "K"} \
                and one_contact(desc, parts[2]):
            cands, why = ["Switch:SW_Push"], "one contact between pads 1 and 2, either way round"
        elif st.get("odd_even") == parts[2] and re.search(r"_2x(\d\d)_P", parts[2]) \
                and refs and refs <= {"J", "P", "X", "CN", "CON", "JP"}:
            cands, why = [f"Connector_Generic:Conn_02x{re.search(r'_2x(..)_P', parts[2]).group(1)}_Odd_Even"], \
                "KiCad's two-row connector symbol: its footprint filter names this land and its pins are exactly the pads"
        elif parts[1] == "Battery" and set(pads) == {"1", "2"} and refs and refs <= {"BT", "BAT", "B", "J", "P", "X", "CN", "CON"} \
                and self.plus_on_pad_1(parts):
            cands, why = ["Device:Battery_Cell"], "one cell: KiCad's land prints its + beside pad 1, the symbol's + pin"
        else:
            return None
        for ref in cands:
            try:
                chain, _ = K.load_symbol(ref, self.http)
                sym = K.convert_symbol(chain, ref.split(":")[-1], None, (), None, [])
            except Exception:
                continue
            pins = {pr[1]["num"] for pr in sym["prims"] if pr[0] == "pin"}
            if ref == "Switch:SW_Push" and pins == {"1", "2"} or ref == "Device:Battery_Cell" and \
                    {pr[1]["num"]: pr[1].get("name") for pr in sym["prims"] if pr[0] == "pin"} == {"1": "+", "2": "-"} or \
                    ref not in ("Switch:SW_Push", "Device:Battery_Cell") and land_symbol_fits(
                    K._props(chain).get("ki_fp_filters", ""), pins, pads, f"{parts[1]}:{parts[2]}"):
                hits.append((ref, chain, why, parts[1] == "Connector_Card" and any(
                    card_extra_pin(pr[1].get("name")) for pr in sym["prims"] if pr[0] == "pin")))
        # a card symbol with a detect / protect / switch pin (SD_Card_Receptacle's CARD_DETECT, WRITE_PROTECT): KiCad
        # drew it after one maker's part, and whether this maker numbers those contacts so is in its own PDF
        return hits[0][:3] if len(hits) == 1 and not hits[0][3] else None

    def plus_on_pad_1(self, parts):
        """One of KiCad's battery lands (parts: 'kicad', 'Battery', name) holds one cell, by its name ('_1x18650'), and
        prints its '+' at pad 1's end only (plus_at_pad)."""
        if not re.search(r"_1x[A-Z0-9.]+(?:mm)?(?:_|$)", parts[2]):
            return False                               # two cells in one holder: not one cell's symbol
        try:
            return plus_at_pad(K.load_footprint(":".join(parts[1:]), self.http)[0]) == "1"
        except Exception:
            return False

    def colour_code_only(self, st, item, ln, row, mpn, land_ref):
        """A KiCad land named after a series (JST_PH_B2B-PH-K_...) and an MPN that goes on with one more code
        (B2B-PH-K-S): is that code only the housing's colour, as the maker's own datasheet for this part says
        (colour_code)? The land's maker must be every maker the BOM and the part search name. -> True, said in tried."""
        ours = [m for m in (row.get("src_manufacturer"), ln.get("manufacturer")) if str(m or "").strip()]
        name = str(land_ref).split(":")[-1]
        if not ours or not all(any(P.same_maker(t, m) for t in name.split("_") if re.fullmatch(r"[A-Za-z][A-Za-z-]+", t))
                               for m in ours):
            return False
        stem = next((t for t in name.split("_") if _pn_token(t)), "")
        if not stem or "x" in stem or not re.sub(r"[\s(].*$", "", str(mpn).upper()).startswith(stem.upper() + "-"):
            return False
        try:
            data, link = self.datasheet_pdf(item, ln, row, st, mpn)
            said = colour_code(pdfium_texts(data), mpn, stem) if data else ""
        except Exception:                              # a PDF that does not read settles nothing
            return False
        if said:
            st["tried"].append(f"kicad: {land_ref} is {stem}'s land, and {link} lists {re.sub('[(].*$', '', mpn)} with "
                               f"{said}, a colour of the housing: the same land, no look needed")
        return bool(said)

    def pin_order(self, st, item, ln, row, mpn, what):
        """The order of a plain transistor's terminals on pins 1, 2, 3 ('GSD', 'BEC') as this MPN's own datasheet
        prints it (ecadlib.pin_text: its pin table or pin drawing), when it prints exactly one -> order or None. Not
        asked when several makers sell the number (the datasheet may be another maker's part)."""
        from . import pin_text as PT
        if row.get("src_several") or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return None
        data, link = self.datasheet_pdf(item, ln, row, st, mpn)
        if not data:
            return None
        # the order must be this part's PACKAGE's: a family sheet prints the TO-92 table as text and draws the SOT-23
        # (review 2026-11-23, 1.4). The package is the land the part was given, by name
        land, doubts = str((st.get("footprint") or {}).get("source") or "").split(":")[-1], []
        try:
            orders = PT.pin_orders_pdf(data, "GSD" if what.endswith("MOS") else "BEC", part=mpn,
                                       package=(land,) if land else (), doubts=doubts)
            drawn = None if orders or doubts else self.letters_drawn(data, what, mpn, land, doubts)
            other = self.letters_of(data, what, land) if len(orders) == 1 else None
            if other and other[0] != orders[0]:                    # words and picture of one sheet that differ settle nothing
                doubts.append(f"it prints {', '.join(orders[0])}, but {other[2]} on page {other[1]} give {', '.join(other[0])}")
                orders = []
            why = self.words_deny(data, mpn, orders[0]) if len(orders) == 1 else None
            if why:
                doubts.append(f"it prints {', '.join(orders[0])}, but {why}")
                orders = []
        except Exception:
            return None
        if drawn:
            st["tried"].append(f"standard: {mpn} ({what}): pins 1, 2, 3 are {', '.join(drawn[0])}: {drawn[2]} on page "
                               f"{drawn[1]} of {link}, which is this package's usual order")
            return drawn[0]
        if len(orders) != 1:
            st["tried"].append(f"standard: {mpn} ({what}): its datasheet's text does not settle the pin order "
                               f"({doubts[0] if doubts else ' and '.join(orders) + ' both agree' if orders else 'no pin table or drawing read'})")
            return None
        st["tried"].append(f"standard: {mpn} ({what}): pins 1, 2, 3 are {', '.join(orders[0])} in {link}, and in no "
                           "other order")
        return orders[0]

    @staticmethod
    def words_deny(data, mpn, order):
        """Why the sheet's words do not let this order of its pins 1, 2, 3 ... stand (pin_drawing.denied), or None."""
        from . import pin_drawing as PD, pin_text as PT
        return PD.denied(PT.page_texts(data), mpn, {str(k): name for k, name in enumerate(order, 1)})

    @staticmethod
    def letters_of(data, what, land):
        """The order the letters of the sheet's own outline give for this land, whatever else the sheet says."""
        from . import pin_drawing as PD
        names = "GSD" if what.endswith("MOS") else "BEC"
        if re.match(r"TO-220-3_", str(land or "")):
            return PD.row_letters(data, names)
        return PD.letters_order(data, names) if PD.THREE_LEAD.search(str(land or "")) else None

    @staticmethod
    def letters_drawn(data, what, mpn, land, doubts):
        """The order a three-lead outline drawn with letters only gives (pin_drawing.letters_order; on a TO-220 land the
        letters along the picture's leads, row_letters), when the sheet and
        that page are this part's and its package's alone (pin_text.package_doubt; else the reason in doubts) and no
        sentence gives a pin another name -> (order, page, how) or None."""
        from . import pin_drawing as PD, pin_text as PT
        texts, got = PT.page_texts(data), Run.letters_of(data, what, land)
        if not got:
            return None
        if not number_listed(texts.values(), mpn):     # '...UR-7' on the sheet of '...U': R may turn the pins round
            doubts.append(f"its outline drawing gives {', '.join(got[0])}, but the sheet does not print the number {mpn}")
            return None
        why = PT.package_doubt(texts, got[1], (land,), 3, part=mpn) or \
            PD.said_otherwise([texts[k] for k in sorted(texts)], mpn, dict(zip("123", got[0])))
        told = None if why else PD.tied_otherwise([texts[k] for k in sorted(texts)], got[0])
        why = why or told and f"the sheet's text says '{told}'"
        if why:
            doubts.append(f"its outline drawing gives {', '.join(got[0])}, but {why}")
            return None
        return got

    def so8_order(self, st, item, ln, row, mpn, what):
        """A single MOSFET's SO-8 pin order ('SSSGDDDD') when this MPN's own datasheet agrees with it and with none of
        the other orders (stdparts.so8_fet_orders) -> order or None. Not asked when several makers sell the number."""
        from . import pin_text as PT
        from . import stdparts as SP
        if row.get("src_several") or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return None
        data, link = self.datasheet_pdf(item, ln, row, st, mpn)
        if not data:
            return None
        want, others = SP.so8_fet_orders()
        # the order must be this part's PACKAGE's (review 2026-11-23, 1.4): the package is the land the part was given
        land = str((st.get("footprint") or {}).get("source") or "").split(":")[-1]
        try:
            texts, figs = PT.page_texts(data), PT.page_figures(data)
            got = {o: PT.check(texts, list(zip(map(str, range(1, 9)), o)), figs, pin_count=8, part=mpn,
                               package=(land,) if land else ()) for o in [want] + others}
            ok = [o for o in got if got[o]["status"] == "agreed"]
            doubt = (PT.package_doubt(texts, got[want].get("page"), (land,) if land else (), 8, got[want].get("where"),
                                      got[want].get("above"), part=mpn) or self.words_deny(data, mpn, want)) if ok == [want] else None
        except Exception:
            return None
        if ok != [want] or doubt:
            st["tried"].append(f"standard: {mpn} ({what}, SO-8): its datasheet's text does not settle pins 1-8 "
                               f"({'it prints ' + ', '.join(want) + ', but ' + doubt if doubt else ', '.join(ok) + ' agree' if ok else 'no pin table or drawing read'})")
            return None
        st["tried"].append(f"standard: {mpn} ({what}): pins 1-8 are {', '.join(want)} in {link}, and in no other "
                           "order a maker prints")
        return want

    def diode_order(self, st, item, ln, row, mpn, what):
        """The roles of a single diode's three leads ('ANK') as this MPN's own datasheet names them in words
        (ecadlib.pin_text.diode_orders), when it names exactly one order -> order or None. Not asked when several
        makers sell the number."""
        from . import pin_text as PT
        if row.get("src_several") or norm_mpn(row.get("src_mpn") or "") != norm_mpn(mpn or ""):
            return None
        data, link = self.datasheet_pdf(item, ln, row, st, mpn)
        if not data:
            return None
        # the order must be this part's PACKAGE's: a family sheet prints the TO-92 table as text and draws the SOT-23
        # (review 2026-11-23, 1.4). The package is the land the part was given, by name
        land, doubts = str((st.get("footprint") or {}).get("source") or "").split(":")[-1], []
        try:
            orders = PT.diode_orders_pdf(data, package=(land,) if land else (), doubts=doubts, part=mpn)
            why = self.words_deny(data, mpn, orders[0]) if len(orders) == 1 else None
            if why:
                orders, doubts = [], [why]
        except Exception:
            return None
        if len(orders) != 1:
            st["tried"].append(f"standard: {mpn} ({what}, three leads): its datasheet's words do not settle which lead "
                               "is the anode and which the cathode" + (f" ({doubts[0]})" if doubts else ""))
            return None
        st["tried"].append(f"standard: {mpn} ({what}): pins 1, 2, 3 are {', '.join(orders[0])} in {link} "
                           "(A anode, K cathode, N not connected), and in no other order")
        return orders[0]

    PDF_LINKS = 6                                     # links a free check tries before it gives up

    def pdfs(self):
        """The PDF store in this run's cache, where the datasheet reader keeps what it downloaded. The app's second step
        and a pick make a Run with no index file: the cache is their HTTP client's (a store of its own asked every site
        again, and a PDF a person had handed over was not found)."""
        if getattr(self, "_pdfs", None) is None:
            index = self._kicad_args[0]
            self._pdfs = D.PdfStore(Path(index).parent if index else getattr(self.http, "dir", None) or self.out, self.http,
                                    download="auto")
        return self._pdfs

    def datasheet_pdf(self, item, ln, row, st, mpn):
        """This MPN's datasheet PDF for a free check (no model): the first of its links that gives a PDF (the part
        search's, the KiCad symbol's, the maker's URL pattern: datasheet.datasheet_urls, as the datasheet reader tries
        them), else the Internet Archive's copy of one that gave none ([datasheet] archive, as the reader asks for it)
        -> (bytes, url) or (None, None). Cached by the HTTP cache; never the hand-off to a person."""
        own = self.own_pdf(mpn)                    # <MPN>.pdf a person or their assistant saved: before every link
        if own[0] is not None:
            if own[1].endswith(ASSISTANT_PDFS):    # what it confirms waits for a person unless ecadlib got it itself
                from . import ds_assistant as DA
                ask = DA.unvouched(DA.root(self.out), own[1].split(" in your assistant's ")[0], own[0], st.get("maker"),
                                   DA.own_links(D.datasheet_urls(item, ln, row, st["found"])), mpn)
                if ask and ask not in st.setdefault("verify", []):
                    st["verify"].append(ask)
            return own
        urls = D.datasheet_urls(item, ln, row, st["found"])   # (--offline: the PDF store reads its cache only)
        if not urls:
            return None, None
        linked, data, prov = [], None, {}
        late = [u for u in urls if u[1].endswith(D.OTHER_MAKER)]   # another maker's sheet: after the Archive's copies too
        for url, where in [u for u in urls if u not in late][:self.PDF_LINKS]:
            try:
                data, prov = self.pdfs().fetch(url, where, part=mpn, handoff=False, mpn=mpn)
                prov = dict(prov, where=where)
                break
            except Exception as e:                 # a refused or broken link: the next one
                linked.append({"url": url, "where": where, "error": str(e)})
        if data is None:
            data, url = self.archived_pdf(mpn, linked)
            prov = {"where": dict(urls).get(url), "archived": {"of": url}}
        for link, where in late if data is None else ():
            try:
                data, prov = self.pdfs().fetch(link, where, part=mpn, handoff=False, mpn=mpn)
                url, prov = link, dict(prov, where=where)
                break
            except Exception:
                continue
        from . import ds_assistant as DA
        ask = data is not None and DA.bom_link(prov, st.get("maker") or (ln or {}).get("manufacturer"), data, mpn)
        if ask and ask not in st.setdefault("verify", []):
            st["verify"].append(ask)
        return data, url

    def package_pdf(self, item, ln, row, st):
        """The PDF package_unconfirmed asks: the very one the land was read from, else this part's (datasheet_pdf)."""
        mpn = str(_par(item).get("Manufacturer Part Number") or "").strip()
        url = str(st.get("read_from") or "")
        if st.get("read_package") and url.startswith(("http://", "https://")):
            try:
                return self.pdfs().fetch(url, "the datasheet read", part=mpn, handoff=False, mpn=mpn)[0], url
            except Exception:                      # noqa: BLE001 -- the part's other links
                pass
        return self.datasheet_pdf(item, ln, row, st, mpn)

    def check_only_pdf(self, item, ln, row, st, mpn, download=True):
        """This MPN's datasheet PDF for a check that can only hold the part (library_symbol_check) -> (bytes, link) or
        (None, why there is none). One on hand first: the part's own file (a PDF an assistant saved is not vouched for
        here: what is only looked at for a contradiction confirms nothing), then a link downloaded before. Else it is
        downloaded, the [datasheet] download ways, in little time (datasheet.QuickStore) - not offline, and not for a
        part that is held for another reason or has no land yet, which nobody gets unseen anyway. download=False: only a
        PDF on hand."""
        own = self.own_pdf(mpn)
        if own[0] is not None:
            return own
        urls = D.datasheet_urls(item, ln, row, st["found"])[:self.PDF_LINKS]
        if not urls:
            return None, "no datasheet link known"
        store = self.__dict__.get("_quick")
        if store is None:
            cfg = getattr(getattr(self, "reader", None), "cfg", None) or D.settings(getattr(self, "rules", None))
            cache = Path(self._kicad_args[0] or self.out / "cache").parent
            store = self._quick = D.QuickStore(cache, self.http, download=D.download_ways(cfg))
            self._on_hand = D.PdfStore(cache, self.http, offline=True)
        for url, where in urls:
            try:
                return self._on_hand.fetch(url, where, part=mpn, handoff=False, mpn=mpn)[0], url
            except Exception:                          # noqa: BLE001 -- not downloaded before, or another part's
                pass
        if store.offline or not download:
            return None, "no PDF of it on this computer" + (" (offline)" if store.offline else "")
        if st["verify"] or "footprint" in st and not st["footprint"]:
            return None, "no PDF of it on this computer, and the part is held anyway (none was downloaded for this check)"
        for other in (getattr(self, "_pdfs", None), getattr(getattr(self, "reader", None), "store", None)):
            for host in getattr(other, "gave_up", None) or ():
                store.dead.setdefault(host, "it did not answer earlier in this run")
        store.budget()
        why = ""
        for url, where in urls:
            try:
                return store.fetch(url, where, part=mpn, handoff=False, mpn=mpn)[0], url
            except Exception as e:                     # noqa: BLE001 -- a refused or broken link: the next one
                why = why or str(e)
        return None, f"no PDF from its links ({why[:200]})"

    def own_pdf(self, mpn):
        """The part's own file (<MPN>.pdf, datasheet.local_datasheet "exact") in the [datasheet] folder, else in
        datasheet/assistant/pdfs with [datasheet] reader = "assistant" (where its request asks your assistant to save a
        PDF ecadlib could not download), as the datasheet reader takes it -> (bytes, "<file> in your ... folder") or
        (None, None). Like a link's PDF (PdfStore.fetch with the MPN), a file that is not a PDF, opens as another kind
        of document or does not name the part is not used. The file's name only, never a path on this machine."""
        if not mpn:
            return None, None
        from . import ds_route as DR
        cfg = getattr(getattr(self, "reader", None), "cfg", None) or D.settings(getattr(self, "rules", None))
        places = [(cfg.get("folder"), "the datasheet folder")]   # (not "your [datasheet] folder": src_datasheet drops those lines)
        if cfg.get("reader") == "assistant" and getattr(self, "out", None) is not None:
            from . import ds_assistant as DA
            places.append((DA.pdf_folder(DA.root(self.out)), ASSISTANT_PDFS))
        for folder, place in places:
            if not str(folder or "").strip():
                continue
            f, _ = D.local_datasheet(folder, mpn, ("exact",))
            # the name is the MPN itself, nothing more: "exact" also takes BAT54-04.pdf for BAT54 (another pinout), which a
            # read reviews but a free check would trust (mentions_part finds BAT54 in BAT54-04's text too)
            if f is None or D._mpn_key(f.stem) != D._mpn_key(mpn):
                continue
            try:
                data = f.read_bytes()
            except OSError:
                continue
            if not D.is_pdf(data) or not D.pdf_complete(data):
                continue
            try:
                texts = DR.page_texts(data, D.MENTION_PAGES)
                said = D.mentions_part(texts, mpn)
                if said is False and (D.pdf_pages(data) or 0) > D.MENTION_BIG:   # a family manual: deeper, as fetch does
                    said = D.mentions_part(DR.page_texts(data, D.MENTION_DEEP), mpn)
                if D.other_document(texts, mpn) or said is False:
                    continue
            except Exception:                         # a PDF that does not read: not this part's, for a free check
                continue
            return data, f"{f.name} in {place}"
        return None, None

    def archived_pdf(self, mpn, linked):
        """The Internet Archive's copy of a link that gave no PDF (datasheet.Reader._archived: only a public link whose
        failure is worth asking about, paced, the copy must name the part) -> (bytes, the link it is a copy of) or
        (None, None). Not asked offline, or with [datasheet] archive off."""
        import types
        cfg = getattr(getattr(self, "reader", None), "cfg", None) or D.settings(getattr(self, "rules", None))
        if not cfg.get("archive") or getattr(self.http, "offline", False) or os.environ.get("ECADLIB_NO_ARCHIVE"):
            return None, None
        finder = types.SimpleNamespace(store=self._pdfs, http=self.http, sleep=time.sleep)
        try:
            data, prov = D.Reader._archived(finder, mpn, linked, [], mpn)
        except Exception:
            return None, None
        return (data, (prov.get("archived") or {}).get("of")) if data is not None else (None, None)

    @staticmethod
    def case_from_search(st, item, ln, row, easyeda_ok=False):
        """The part search's case text for this exact MPN, when the BOM says nothing of the package itself (no footprint,
        no package or chip size in the description: then the two could disagree), the MPN is not sold by several
        makers the BOM does not pick between (a clone's case is not this part's) and the listing does not say the part
        has more than the two ends its size has pads for (_search_refuses) -> text or ''."""
        from . import stdparts as SP
        from .kicad_index import PKG_RE
        case = SP.case_text(row.get("src_package"))
        if not case or row.get("src_several") or (easyeda_case(row) and not easyeda_ok) \
                or _search_refuses(row, case_land(case, "R") or ""):      # an array's size names no two-pad land
            return ""
        if any(str(x or "").strip() for x in (ln.get("footprint"), item["footprint"].get("kicad"), st.get("hint_fp"))):
            return ""
        said = " ".join(str(x or "") for x in (item.get("description"), ln.get("description"), ln.get("value")))
        if PKG_RE.search(said) or SP._free_attrs(said) or SP.chip_size(said) or re.search(
                r"(?i)\b(?:DIP|PDIP|SIP|TO-?\d+|SOT|SOD|DO-?\d+|QFP|BGA|LGA|DFN|QFN|SON|MELF|DPAK)", said):
            return ""
        return case

    def pad_numbers(self, st):
        """The numbered copper pads of the footprint built for a part (its .kicad_mod): {'1', '2'}; a mounting hole's
        unnumbered NPTH is none. None when there is no file to read."""
        f = (st.get("footprint") or {}).get("kicad_mod")
        try:
            text = (self.out / f).read_text(encoding="utf-8") if f else None
        except OSError:
            text = None
        if text is None:
            return None
        return {m.group(1) for m in PAD_NUMBER.finditer(text) if m.group(1)}

    def land_places(self, st):
        """land_holes of the footprint built for a part, or None when it cannot be read."""
        try:
            return land_holes((self.out / st["footprint"]["kicad_mod"]).read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def many_pads(self, *names):
        """True when the KiCad land one of these BOM names is has more than two numbered pads."""
        if "kicad" not in self.sources:
            return False
        ref = next((r for n in names if str(n or "").strip() for r in [self.kicad().footprint(str(n).strip())] if r), None)
        try:
            text = K.load_footprint(ref, self.http)[0] if ref else ""
        except Exception:                          # (not to be had: src_kicad says so when it builds the land)
            return False
        return len({m.group(1) for m in PAD_NUMBER.finditer(text) if m.group(1)}) > 2

    def drawn_as(self, st, ln, finished=False):
        """st["drawn"]: {"symbol": the symbol built, "names": {the name of a symbol a line with this part number was drawn with: why that is
        another part's, '' for a stand-in or a name KiCad does not know}}, for drawn_clash, which asks it of every line on every run. What
        was compared with this very symbol before is not fetched again. finished: a part of an earlier run, which stays as it is while KiCad does
        not answer (LATER), unless the line names a symbol it did not when the part was built."""
        own, was = st.get("symbol") or {}, st.pop("drawn", None) or {}
        lines = [x for x in (ln, *(x for x, _ in ln.get("other_lines") or ())) if _number_of(x)]
        names = dict.fromkeys(n for x in lines for n in _drawn_names(x))
        if names and own.get("source") and own.get("file"):
            before, pins = (was.get("names") or {}) if was.get("symbol") == own["source"] else {}, self.symbol_pins(st)
            names = {n: self._drawn_with(st, n, pins, lines[0]["mpn"]) if before.get(n, LATER) in (NOT_COMPARED, LATER) else before[n] for n in names}
            line = _line_given(st) if finished else None
            if line is not None:
                old = {n for x in (line, *(x for x, _ in line.get("other_lines") or ())) for n in _drawn_names(x)}
                names = {n: LATER if why == NOT_COMPARED and (n in old or not line) else why for n, why in names.items()}
            st["drawn"] = {"symbol": own["source"], "names": names}

    def _drawn_with(self, st, name, pins, mpn):
        """Why the KiCad symbol of this name is another part's than the one built (drawn_differs), ''. A shorter name (BAT54) may be any that begins so,
        the number's own up to a dash its family's (AMS1117 for AMS1117-3.3, though KiCad's is the adjustable one).
        With KiCad's library switched off nothing is fetched: the list of names in ecadlib says whether it has the two in one library."""
        if self.sources and "kicad" not in self.sources:
            theirs, ours = (_kicad_kind(n)[1] for n in (name, mpn or ""))
            return f"KiCad has it in its library {'/'.join(sorted(theirs))}" if theirs and ours and not theirs & ours else ""
        if re.match(rf"(?i){re.escape(name)}[-_/. ]", mpn or ""):
            return ""
        lib, own = self.kicad(), st["symbol"]["source"].removeprefix("kicad:")
        refs = lib._norm.get(norm_mpn(name)) or []
        if not refs:
            ref, how = lib.find_symbol(name)                          # (LM358N: with its ordering letters)
            refs = [ref] if ref and "wildcards" not in how else [r for n in sorted(_kicad_kind(name)[0]) if n.startswith(norm_mpn(name)) for r in lib._norm.get(n) or []]
        logic = re.fullmatch(r"(?:SN|MC|CD|HEF|NLV|MM|DM)?74[A-Z]{1,5}(\d[GT]\d{2,3}|\d{2,5})", norm_mpn(name)) if not refs else None
        if logic:                                                     # (KiCad has the 74LS08, not the 74HC08: one function, one pinout)
            refs = [r for n, found in lib._norm.items() if re.fullmatch(rf"74[A-Z]{{1,5}}{logic[1]}", n) for r in found]
        refs = [r for r in refs if not r.startswith(("power:", "Simulation_SPICE:"))]
        if not refs or len(refs) > 24 or own in refs:
            return ""
        whys = []
        for ref in refs:
            try:
                if st["symbol"].get("pin_names"):                      # (its pins took the maker's names: write_pin_names)
                    pins = {str(n): s for n, s in chain_pins(K.load_symbol(own, self.http)[0], own)}
                whys.append(drawn_differs(K.load_symbol(ref, self.http)[0], ref, pins, _kicad_facts(st).get("facts")))
            except Exception:                              # noqa: BLE001 -- not fetched or not readable: a person looks
                whys.append(NOT_COMPARED)
            if not whys[-1]:
                return ""
        return whys[0]

    def symbol_pins(self, st):
        """The pins of the symbol built for a part: {number: name}, {} when there is no file to read."""
        f = (st.get("symbol") or {}).get("file")
        try:
            syms = AL.read_schlib(self.out / f)[1] if f else []
        except Exception:                              # noqa: BLE001 -- an unreadable symbol is the release check's hold
            return {}
        return {r["num"]: r.get("name") or "" for s in syms[:1] for r in s["records"] if r.get("RECORD") == "2"}

    @staticmethod
    def saved_read(rd, job):
        """An answer saved for this read: in the result cache, or (reader = "assistant") an answer.json your assistant
        wrote for this very request, which reaches the result cache only once the read runs (measured 2026-12-01: 7
        parts of 31 read under the plain hint asked to be read again when the description's package was added)."""
        if rd.answered(job):
            return True
        if getattr(rd, "assistant", None) is None:
            return False
        from . import ds_assistant as DA
        for k in [job.get("key"), *job.get("earlier_keys", [])]:
            try:
                if k and DA.answer(rd.assistant, dict(job, key=k)) is not None:
                    return True
            except Exception:                         # a broken answer.json is still an answer to this request
                return True
        return False

    @staticmethod
    def read_job(rd, st, item, ln, mpn, urls, fp_name, maker):
        """The datasheet read's job. Its package hint is the footprint name; when that names no package (no Footprint
        column: it is the part's own name) and the BOM's description does ("Cortex-M0+ MCU, LQFP-64"), the description's
        package words are added, so the pages sent are that package's and the read is asked for that package's drawing
        (clear-rate run 2026-12-01: STM32G071RBT6 was sent its WLCSP25 and UFQFPN48 pages, MSP430FR2633IRHBR an RGE24
        page; neither read could find its drawing). An answer already saved under the plain hint is kept, so no read is
        asked or paid for twice. The cross-check's "BOM package" stays the footprint name (job["bom_package"]): words in
        a description are no independent source for it."""
        def make(hint):
            return rd.job(mpn or item["name"], urls, hint, name=item["name"], fp_needed=not st["footprint"],
                          mpn=mpn or None, maker=maker)
        job = make(fp_name)
        words = description_package(item, ln, fp_name)
        if words and not Run.saved_read(rd, job):
            job = make(f"{fp_name} ({words})")
        job["bom_package"] = fp_name
        return job

    def src_datasheet(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        st["tried"] = [t for t in st["tried"] if "waiting for your OK to read it with AI" not in t   # asked again now
                       and "your [datasheet] folder" not in t]     # said below as the folder is now (`batch PLAN`)
        urls = D.datasheet_urls(item, ln, row, st["found"])
        cfg = getattr(self.reader, "cfg", None) or D.settings(self.rules)   # the reader's [datasheet] settings
        local = None if urls else D.local_datasheet(cfg.get("folder"), mpn or item["name"])[0]   # [datasheet] folder
        place = "datasheet folder"
        if not urls and local is None and cfg.get("reader") == "assistant":
            # no link, but the part's own PDF saved in datasheet/assistant/pdfs (as its request asks for a link that won't
            # download): Reader.job reads it there, and the free checks do (own_pdf); a family or other part's file is not
            from . import ds_assistant as DA
            # (checked as the free checks check it: a whole PDF that names the part; else said, so it is replaced)
            f = D.local_datasheet(DA.pdf_folder(DA.root(self.out)), mpn or item["name"], ("exact",))[0]
            if f is not None and D._mpn_key(f.stem) == D._mpn_key(mpn or item["name"]):
                try:
                    data = f.read_bytes()
                except OSError:
                    data = b""
                bad = ("is not a PDF (a web page saved as .pdf?): replace it with the PDF" if not D.is_pdf(data) else
                       "is cut off (the download stopped early): replace it with the whole PDF"
                       if not D.pdf_complete(data) else None)
                if bad is None and not (self.own_pdf(mpn or item["name"])[1] or "").endswith(ASSISTANT_PDFS):
                    bad = f"does not name {mpn or item['name']} or is not a datasheet: replace it with the part's own datasheet"
                if bad:
                    st["tried"].append(f"datasheet: {f.name} in your assistant's pdfs folder {bad}")
                else:
                    local, place = f, "saved by your assistant"
        # (no link: [datasheet] web_search may find one, with a key to bill the search to)
        if not urls and local is None and not (cfg.get("web_search") and (self.api_key or getattr(self.reader, "key", None))):
            note = D.folder_problem(cfg.get("folder"))
            st["tried"].append("datasheet: no datasheet URL known" + (f"; {note}" if note else ""))
            if (nobody := no_listing(row, mpn)):
                st["tried"].append(nobody)
            self.reading(st)                          # (no link: none refused)
            return
        # (the folder file's name only, never its path)
        first = urls[0] if urls else (local.name, place) if local else ("a web search", "web search")
        maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0] or None
        if self.reader is None:
            self.reader = D.Reader(self.out, Path(self._kicad_args[0] or self.out / "cache").parent, self.api_key, self.rules, self.http)
        rd = self.reader
        if getattr(rd, "offline", False) and not rd.estimate_only and getattr(rd, "assistant", None) is None:
            # --offline: an answer already cached, else none (reader = "assistant" sends nothing anywhere: its reads
            # are still asked for offline, from a PDF already downloaded or saved; MCP assistant_reads, 2026-12-01)
            try:
                job = self.read_job(rd, st, item, ln, mpn, urls, fp_name, maker)
                job["search_package"] = case_land(search_case(row)) or ""   # an independent source (crosscheck)
                job["search_description"] = str(row.get("src_description") or "")   # the part's kind (pin_drawing)
                job["search_several"] = bool(row.get("src_several"))   # (several makers listed: it may be another's part)
                job["search_case"], job["bom_text"] = search_case(row), str(item.get("description") or "")   # (bridge_land)
                job["mpn"], job["designator"] = mpn or "", str(ln.get("designator") or "")   # (kicad_land_adopted)
                job["two_pad"] = two_pad_said(item, ln, row, mpn)   # a fuse: no pin list by nature (two_pad_symbol)
                job["search_device"] = str(row.get("src_package_device") or "") if search_case(row) else ""
                if self.reading(st) and not rd.answered(job):
                    self.refused(st, job, None, cfg.get("folder"))
                self.folder_file_failed(st, job)
                res = rd.cached(job)
            except CC.Held as e:
                self.cross_check_held(st, e, job, fp_name, sym_name)
                return
            except D.DatasheetError:
                res = None
            if res is None:
                st["tried"].append(f"datasheet: {D.OFFLINE} ({first[0]})")
                return
            self.put_datasheet(st, res, job, fp_name, sym_name, "cached")
            return
        if not rd.key and not rd.estimate_only and getattr(rd, "assistant", None) is None:
            # no key: an answer saved earlier (a paid read, or one your assistant gave over MCP) still builds the
            # part, so a `--refresh` without the key keeps it (2026-12-01). Looked for only when some answer is saved,
            # so a first run with no key downloads nothing it cannot read.
            res = job = None
            if rd.results.any():
                try:
                    job = rd.job(mpn or item["name"], urls, fp_name, name=item["name"], fp_needed=not st["footprint"],
                                 mpn=mpn or None, maker=maker)
                    job["search_package"] = case_land(search_case(row)) or ""
                    job["search_description"] = str(row.get("src_description") or "")
                    job["search_several"] = bool(row.get("src_several"))
                    job["search_case"], job["bom_text"] = search_case(row), str(item.get("description") or "")   # (bridge_land)
                    job["two_pad"] = two_pad_said(item, ln, row, mpn)   # a fuse, as a keyed run reads it (two_pad_symbol)
                    was, rd.cached_only = getattr(rd, "cached_only", False), True    # never a feedback turn: no key
                    try:
                        res = rd.cached(job)
                    finally:
                        rd.cached_only = was
                except CC.Held as e:
                    self.cross_check_held(st, e, job, fp_name, sym_name)
                    return
                except D.DatasheetError:
                    res = None
            if res is None:
                st["tried"].append(f"needs datasheet reader (no API key): {first[0]} ({first[1]})")
                return
            self.put_datasheet(st, res, job, fp_name, sym_name, "cached")
            return
        if not getattr(rd, "_recollected", False):    # answers paid for in earlier batches, before a parser fix
            rd._recollected = True
            rd.recollect()
        refused_before = self.reading(st)             # (a link that no longer gives a PDF at all: said no more)
        job = self.read_job(rd, st, item, ln, mpn, urls, fp_name, maker)
        job["search_package"] = case_land(search_case(row)) or ""   # an independent source (crosscheck)
        job["search_description"] = str(row.get("src_description") or "")   # the part's kind (pin_drawing)
        job["search_several"] = bool(row.get("src_several"))   # (several makers listed: it may be another's part)
        job["search_case"], job["bom_text"] = search_case(row), str(item.get("description") or "")   # (bridge_land)
        job["mpn"], job["designator"] = mpn or "", str(ln.get("designator") or "")   # (kicad_land_adopted)
        job["two_pad"] = two_pad_said(item, ln, row, mpn)   # a fuse: no pin list by nature (two_pad_symbol)
        job["search_device"] = str(row.get("src_package_device") or "") if search_case(row) else ""
        if refused_before and not rd.answered(job):   # (an earlier answer: the API fetched the link)
            self.refused(st, job, None, cfg.get("folder"))
        self.folder_file_failed(st, job)
        try:
            res = hit = rd.cached(job)
            if res is None and rd.deferred:
                rd.submit(job)
                self.waiting.append((st, job, fp_name, sym_name))
                at = ", ".join(x for x in (job["url"], job["where"]) if x)
                st["tried"].append(f"datasheet: queued for the batch ({at})")
                return
            res = res or rd.read_now(job)
        except CC.Held as e:
            self.cross_check_held(st, e, job, fp_name, sym_name)
            return
        except Exception as e:
            self.read_failed(st, job, e, cfg.get("folder"), rd.answered(job, e))
            raise
        self.put_datasheet(st, res, job, fp_name, sym_name, "cached" if hit else "")

    @staticmethod
    def reading(st):
        """The datasheet is fetched or read again (`datasheet batch PLAN` keeps each part's state): an earlier run's
        refused-download advice is taken out -> whether there was one. `refused(st, job, None, folder)` says it again,
        as the folder is now, while the maker's site still refuses the link it is sent as and the API has not answered
        it (Reader.answered); an answer that comes back takes it out (put_datasheet, cross_check_held, read_failed,
        flush_datasheets)."""
        had = any(r.startswith("datasheet download refused by ") for r in st["review"])
        st["review"][:] = [r for r in st["review"] if not r.startswith("datasheet download refused by ")]
        return had

    @staticmethod
    def folder_file_failed(st, job):
        """The part's own file in the [datasheet] folder is no PDF (a web page saved as .pdf) or does not read: said
        first, so the person replaces it instead of saving it again under the same name."""
        bad = D.folder_failure(job.get("prov"))
        if bad:
            st["tried"].append(f"datasheet: {bad}")

    @staticmethod
    def refused(st, job, error, folder=None):
        """A maker's site refused the PDF here and the API's fetcher failed too: the cause and the way round it, which
        the release check shows in place of "no footprint". error: the API's, or None (`reading`). folder: [datasheet]
        folder (the review keeps its name)."""
        line = D.refused_line(job, error, folder)
        if line and line not in st["review"]:
            st["review"].append(line)

    @staticmethod
    def read_failed(st, job, error, folder=None, answered=False):
        """The read failed. answered (Reader.answered): the API answered it (declined, not readable, its cross-check
        not sent), so it fetched the link: an earlier run's advice goes, as on a read; an error before any answer leaves
        it. The API's fetcher failing says it."""
        if answered:
            Run.reading(st)
        Run.refused(st, job, error, folder)

    def note_read_pins(self, st, pins, groups=()):
        """The lead and ball numbers a datasheet read of this part lists (datasheet.read_pin_numbers) and the leads it
        joins with the pad (read_pin_groups), kept for this run only, never in the saved state (a 484-ball list per
        part): EasyEDA's land, asked after a read that is not built, needs a pad for each unless a standard land vouches
        for it (easyeda_land). pins None forgets them."""
        book = self.__dict__.setdefault("_read_pins", {})
        if pins is None:
            book.pop(st.get("name"), None)
            return
        pins = [str(x) for x in pins if str(x or "").strip()] if isinstance(pins, (list, tuple)) else []
        groups = [list(map(str, g)) for g in groups or () if isinstance(g, (list, tuple))] \
            if isinstance(groups, (list, tuple)) else []
        book[st.get("name")] = (pins, groups)

    def read_pins_of(self, st):
        """(pins, groups) a read of this part noted this run (note_read_pins), or ([], [])."""
        return self.__dict__.get("_read_pins", {}).get(st.get("name")) or ([], [])

    def easyeda_after(self, st, args):
        """A part whose datasheet read waits for the batch: EasyEDA is asked after its answer (flush_datasheets)."""
        self.__dict__.setdefault("_easyeda_after", {})[id(st)] = args

    def easyeda_now(self, st, args):
        """EasyEDA asked for a part whose batch read's answer is in (built, held or failed), as the source loop asks it:
        only for a half still missing; a failure is the part's own."""
        if st["symbol"] and st["footprint"]:
            lc = f" {st['easyeda_lcsc']}" if st.get("easyeda_lcsc") else ""
            st["tried"].append(f"easyeda{lc}: not needed (the other sources built the part)")
            return
        item, ln, row, kind, mpn, fp_name, sym_name = args
        had = (st["symbol"], st["footprint"])
        try:
            self.src_easyeda(st, item, ln, row, kind, mpn, fp_name, sym_name)
        except Exception as e:                        # noqa: BLE001 -- one bad source or part must not stop the run
            st["tried"].append(f"easyeda: failed ({type(e).__name__}: {e}{_where(e)})")
            checks_cut_short(st, had, "easyeda", e)

    def round_lamp(self, st, res, job, fp_name, sym_name):
        """A round 5 or 3 mm two-lead LED, proved from the read and its second read (round_led.land): KiCad's own land and
        its Device:LED, whose pin and pad 1 are the cathode, in place of a pin header with the read's pitch -> True when
        both were put. Nothing of the read's numbers is built, so its pads, body and pin numbers hold nothing."""
        from . import round_led as RL, pin_text as PT
        mine = str((st.get("symbol") or {}).get("source") or "") == "kicad:Device:LED"      # (the BOM's designator says LED)
        if not res or st["footprint"] or st["symbol"] and not mine or st.get("hint_fp") or st.get("alternate") or job.get("search_several") or \
                str(D.settings(getattr(self, "rules", None)).get("standard_land") or "auto") == "off":
            return False
        try:
            text = "\n".join(PT.page_texts(job.get("data")).values()) if job.get("data") else ""
        except Exception:                             # noqa: BLE001 -- no text layer: the reads' lens size has to do
            text = ""
        pins = [(q.get("num"), q.get("name")) for q in (res.get("symbol") or {}).get("pins") or ()]
        name, why = RL.land(res.get("spec") or {}, pins, (res.get("sidecar") or {}).get("notes"),
                            (res.get("cross_check") or {}).get("checks"),
                            job.get("search_description") or job.get("bom_text"), text, (res.get("sidecar") or {}).get("dimensions"))
        if not name:
            if RL.TYPES >= {(res.get("spec") or {}).get("package_type")} and re.search(r"\bLEDs?\b", str(job.get("search_description") or "")):
                st["tried"].append(f"kicad: no round LED lamp's land taken: {why}")
            return False
        ref = f"LED_THT:{name}"
        try:
            text, _ = K.load_footprint(ref, self.http)
            chain, _ = K.load_symbol("Device:LED", self.http)
        except Exception as e:                        # noqa: BLE001 -- the library did not answer: held as before
            st["tried"].append(f"kicad: {ref} could not be read ({type(e).__name__})")
            return False
        self.put_fp(st, text, fp_name, f"kicad:{ref}", self.http)
        if not mine:
            self.put_kicad_sym(st, chain, sym_name, fp_name, "kicad:Device:LED", kicad_params(job.get("mpn") or "", False))
        st["tried"].append(f"kicad: footprint {ref} and symbol Device:LED: {why}")
        self.whose_pdf(st, res)
        return True

    def plain_diode(self, st, res, job, fp_name, sym_name):
        """One plain two-lead diode whose datasheet, not the parts list, names the case (plain_diode.land): the checked D_*
        land and the diode symbol, as the standard source gives for a named case -> True when both were put."""
        from . import pin_text as PT, plain_diode as PD, stdparts as SP
        pins = [q for q in (res.get("symbol") or {}).get("pins") or () if str(q.get("name") or "").strip()]
        if st["footprint"] or st["symbol"] or st.get("hint_fp") or st.get("alternate") or job.get("search_several") or pins or \
                (res.get("spec") or {}).get("pin_count") != 2 or not job.get("data") or \
                str(D.settings(getattr(self, "rules", None)).get("standard_land") or "auto") == "off":
            return False
        try:
            name, kind, why = PD.land(res["spec"], (res.get("cross_check") or {}).get("checks"), PT.page_texts(job["data"]),
                                      job.get("mpn") or job.get("part"), job.get("search_description") or job.get("bom_text"))
        except Exception as e:                        # noqa: BLE001 -- no text layer or an odd read: held as before
            name, why = None, f"the check could not run ({type(e).__name__})"
        if not name:
            if re.search(r"(?i)\bdiodes?\b", str(job.get("search_description") or "")):
                st["tried"].append(f"standard: no plain diode's land taken: {why}")
            return False
        sp, mpn = SP.spec(name), job.get("mpn") or ""
        height = F.dim(res["spec"]["height_max"])[2] if res["spec"].get("height_max") else None
        self.put_fp(st, SP.build(name, RU.density_for(sp, self.rules))[0], fp_name, f"standard:{SP.kicad_ref(name)}", None, height,
                    "datasheet height_max" if height else "", sp)
        text, sym = SP.symbol_text(kind, mpn)
        self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(text), sym)], sym_name, fp_name, f"standard:{sym}", [("MPN", mpn)] if mpn else [])
        st["tried"].append(f"standard: footprint {SP.kicad_ref(name)} and symbol {sym}: {why}")
        self.whose_pdf(st, res)
        return True

    @staticmethod
    def whose_pdf(st, res):
        """The library's own land and symbol are used, but that the part is that one its PDF says: where the PDF may be another
        part's, a person confirms it."""
        whose = [str(r) for r in res.get("needs_review") or () if UNSURE_READ.search(str(r))]
        if whose:
            st["verify"].append(f"datasheet: a person confirms the PDF read is this part's ({whose[0][:300]})")

    def cross_check_held(self, st, e, job=None, *names):
        """A datasheet read whose cross-check disagreed: nothing is written; both values go to the review."""
        Run.reading(st)                               # (an answer came back: no refused-download advice)
        if job is not None and self.round_lamp(st, getattr(e, "res", None), job, *names):
            return
        st["cross_check"] = {"status": "disagreed", "summary": CC.summary_line(e.record)}
        self.note_read_pins(st, getattr(e, "read_pins", None) or [], getattr(e, "read_groups", None) or [])   # (easyeda_land:
        #                                                         the read's leads; the read itself is not built)
        st["tried"].append("datasheet reader: held, the cross-check disagrees (see datasheet/*.review.md)")
        st["review"].append(HL.coded("xcheck.disagreed", f"cross-check disagrees, nothing written: {CC.summary_line(e.record)}"))

    def flush_datasheets(self, log=print, record=None):
        """Send the parts queued for the datasheet batch and build what came back; then EasyEDA, asked last, for a half
        the read did not build (easyeda_after), and the checks once the sources are done (finish_part). record: the
        run's rebuild.Recorder, so what is fetched now goes into the part's lock inputs as well."""
        from contextlib import nullcontext
        if not self.waiting:
            return
        try:
            done = self.reader.flush()
        except D.DatasheetError as e:
            done = {job["key"]: e for _, job, _, _ in self.waiting}
        for st, job, fp_name, sym_name in self.waiting:
            with record.part(st["name"]) if record is not None else nullcontext():
                self._flush_one(st, job, fp_name, sym_name, done.get(job["key"]))
            self._more_inputs(st, record)
        self.waiting = []

    def land_looks(self, record=None):
        """KiCad's footprints against the maker's drawings, once every part has been read: a look there turns a warning into
        a yes or a no, while a part whose read finds the cost cap used up has nothing at all (audit 2026-12-22: the looks at 10
        KiCad chips left no money for the one part to read). They take what the cap has left."""
        from contextlib import nullcontext
        self.say_looks_cost()
        while self.looks_after:
            st, item, ln, row = self.looks_after[0]
            with record.part(st["name"]) if record is not None else nullcontext():
                self.kicad_land_drawn(st, item, ln, row)
            self._more_inputs(st, record)
            self.looks_after.pop(0)

    def say_looks_cost(self):
        """What the looks at library footprints can cost, said before the first is sent: they are paid, though the parts
        themselves came free from the library."""
        from . import ai_cost as AC, drawing_read as DRD
        rd = self.reader
        if self.drawing_check_off() or rd is None or not getattr(rd, "key", None) or getattr(rd, "assistant", None) is not None \
                or getattr(rd, "estimate_only", False) or not hasattr(self, "log") \
                or not AC.looks_wanted(self.rules, getattr(self, "looks", None)):
            return
        names = [st["name"] for st, item, _, _ in self.looks_after
                 if not DRD.saved_look(rd, str(_par(item).get("Manufacturer Part Number") or "").strip())]
        if names:
            self.log(f"  {AC.looks_text(names, getattr(rd, 'model', None), self.rules)} The cost cap holds for them too; "
                     'pad_drawing_check = "reads" under [datasheet] leaves library footprints out.')

    @staticmethod
    def _more_inputs(st, record):
        """What was fetched for a part after its own turn, into its lock inputs as well."""
        got = record.take(st["name"]) if record is not None else None
        if got:                                       # (EasyEDA's component, a maker land fetched after the batch)
            seen = {(e.get("method"), e.get("url")): e for e in list(st.get("inputs") or []) + got}
            st["inputs"] = sorted(seen.values(), key=lambda e: (str(e.get("url")), str(e.get("method"))))

    def _flush_one(self, st, job, fp_name, sym_name, r):
        """One queued part's batch answer r (a result, a hold, an error, "estimate only", "pending ..." or None)."""
        if isinstance(r, CC.Held):
            self.cross_check_held(st, r, job, fp_name, sym_name)
        elif isinstance(r, dict):
            had = (st["symbol"], st["footprint"])
            try:
                self.put_datasheet(st, r, job, fp_name, sym_name, r["sidecar"].get("via") or "batch")
            except Exception as e:
                st["tried"].append(f"datasheet: failed ({type(e).__name__}: {e})")
                checks_cut_short(st, had, "datasheet", e)     # review 2026-12-06 (R1): as Run.resolve does
        elif isinstance(r, Exception):
            st["tried"].append(f"datasheet reader: failed ({r})")
            self.read_failed(st, job, r, (getattr(self.reader, "cfg", None) or D.settings(self.rules)).get("folder"),
                             self.reader.answered(job, r))
        elif r == "estimate only":                    # priced, not sent: the person approves the cost first
            st["tried"].append(f"datasheet: waiting for your OK to read it with AI ({job['url'] or job['where']})")
        else:
            st["tried"].append(f"datasheet: {r or 'not sent'}" + ("; run again to collect" if str(r).startswith("pending") else ""))
            if self.reader.answered(job):          # (pending: next step: an answer came back, the route goes on)
                self.reading(st)
        later = self.__dict__.get("_easyeda_after", {}).pop(id(st), None)
        if later and not str(r).startswith("pending"):   # (the batch's answer not in: the run that collects it asks
            #                                              EasyEDA. The app's free pass, priced and not read, asks it
            #                                              now, as it did; `ecadlib datasheet estimate` never queues it)
            self.easyeda_now(st, later)
        elif later:
            st["tried"].append("easyeda: not asked yet: the datasheet batch's answer is not in; EasyEDA is asked after "
                               "it, on the run that collects it")
        for k in ("easyeda_answer", "easyeda_mismatch", "easyeda_lcsc"):   # (the run's own notes: not kept)
            st.pop(k, None)
        self.note_read_pins(st, None)
        fin = self.__dict__.get("_finish_after", {}).pop(id(st), None)
        if fin:
            self.finish_checked(st, *fin)

    def standard_land(self, spec, known=None, maker=None):
        """[datasheet] standard_land: a read whose pin count, pitch, body and exposed pad name exactly one checked standard
        package (stdparts.identify) -> (table name, how, why it is used) or None. off (the default): never. auto: when
        the read left a number blank or gave no land of its own (the maker's recommended land, when printed, is kept);
        always: whenever it identifies one. known: the packages the PDF's own ordering key or ordering table name for
        this part (ds_route, "QFP144"); when it is one, a read that left the pitch or body blank can still name the
        one checked package of that family and pin count that fits what it did read."""
        from . import stdparts as SP
        mode = str(D.settings(self.rules).get("standard_land") or "auto")
        if mode == "off":
            return None
        known = list(known or [])
        name, how = SP.identify(spec, known[0] if len(known) == 1 else None, maker)
        if not name:
            return None
        own = spec.get("land") or spec.get("pad_table")
        if mode == "auto" and own and not spec.get("unresolved"):
            return None
        why = ("the read left " + ", ".join(spec["unresolved"]) + " blank") if spec.get("unresolved") else \
            "the datasheet gives no land of its own" if not own else "[datasheet] standard_land = always"
        return name, how, why

    def dip_land(self, res, job):
        """A plain DIP the datasheet draws nowhere (stdparts.dip_rescue: the BOM's DIP-N, the read's pins 1..N and the
        one body size the PDF prints for the package) -> (KiCad's DIP-N_W<row>mm, how, why) or None. Never with
        [datasheet] standard_land = off (no standard land stands in for the datasheet's)."""
        from . import stdparts as SP
        rd = getattr(self, "reader", None)
        cfg = getattr(rd, "cfg", None) or D.settings(getattr(self, "rules", None))   # as crosscheck.dip_possible reads it
        if rd is None or not job.get("data") or not hasattr(rd, "_page_texts") or \
                str(cfg.get("standard_land") or "auto") == "off":
            return None
        try:
            name, how = SP.dip_job(res.get("spec") or {}, [q.get("num") for q in (res.get("symbol") or {}).get("pins") or []],
                                   job, lambda: rd._page_texts(job["data"], job.get("src_hash")))
        except Exception:                             # noqa: BLE001 -- no page text or an odd read: no rescue
            return None
        if name and SP.DIP_DRAWN_SIZES <= {k for k, v in (res.get("spec") or {}).items() if v is not None}:
            return (name, how, "the datasheet draws this DIP but prints no hole or land; a plain DIP's land is fixed by "
                    "its pin count and rows")
        return (name, how, "the datasheet draws no outline of this DIP, only its body size; a plain DIP's land is "
                "fixed by its pin count and rows") if name else None

    def bridge_land(self, res, job):
        """An in-line bridge rectifier whose datasheet prints its case and no copper (stdparts.bridge_rescue) ->
        (KiCad's land for the case, how, why, {the read's pin number: KiCad's}) or None. Never with [datasheet]
        standard_land = off (no standard land stands in for the datasheet's)."""
        from . import stdparts as SP
        rd = getattr(self, "reader", None)
        cfg = getattr(rd, "cfg", None) or D.settings(getattr(self, "rules", None))
        if str(cfg.get("standard_land") or "auto") == "off":
            return None
        try:
            name, ren, how = SP.bridge_job(res.get("spec") or {}, [(q.get("num"), q.get("name")) for q in
                                                                   (res.get("symbol") or {}).get("pins") or []], job)
        except Exception:                             # noqa: BLE001 -- an odd read: no rescue
            return None
        return (name, how, "the datasheet prints the case but no hole or land, so KiCad's land for the case stands in",
                ren) if name else None

    def maker_land(self, st, res, job, fp_name, url):
        """The maker's recommended land wins over a standard table's (Oliver 2026-11-25): a part whose footprint the
        standard source built (KiCad's checked land for the package the part search names) and whose datasheet is
        read anyway for its symbol. When that read gives the maker's own land, a second read of the land drawing
        gives every pad the same place and size (crosscheck.land_second), and the land is this package's (each pad
        on the standard land's pad of that number: near_standard), the read's footprint replaces the standard one
        -> the cross-check record it is released on. Otherwise None and nothing changes: the standard land stays, said
        in the part's review. Never a new hold, but one: a second read still waiting for your assistant (the part
        waits for the answer rather than changing its pads after it was released).
        Review 2026-11-25: the read's own body (and exposed pad) must be the standard package's by the table's numbers
        (the second read reads the same PDF, so a family datasheet's other drawing can be read the same way twice);
        a second read that set a difference aside or quotes instruction-like text confirms nothing; a file another
        part shares is never rewritten (the land gets a file of its own); a failed write puts every file back."""
        from . import ds_route as DR, stdparts as SP
        fp = st.get("footprint") or {}
        spec = res.get("spec") or {}
        rd = getattr(self, "reader", None)
        if not str(fp.get("source") or "").startswith("standard:") or not fp.get("kicad_mod") or st.get("alternate") \
                or not isinstance(spec, dict) or not (spec.get("land") or spec.get("pad_table")) \
                or rd is None or getattr(rd, "estimate_only", False) or CC.mode_of(getattr(rd, "cfg", None)) == "off" \
                or not (st.get("symbol") or (res.get("symbol") or {}).get("pins")):    # (no pins: held in put_datasheet)
            return None
        stay = lambda why: st["review"].append(f"maker land: the datasheet prints its own land, but {why}; the standard "
                                               f"land {fp['source'].split(':', 1)[1]} is used") and None
        owed = lambda why: st["verify"].append(f"maker land: {why}; the maker's land replaces the standard land "
                                               f"{fp['source'].split(':', 1)[1]} when that read agrees with it pad by "
                                               "pad") and None
        if any(unsure_read(r) for r in res.get("needs_review") or ()):
            return stay("the PDF or its drawing may not be this part's")
        if getattr(rd, "assistant", None) is not None:  # daily test 12-08: its second read would be the same reader on
            #   the same PDF, and an assistant's land never replaces the standard one (12-01, D4): nothing to ask it
            return stay("its second read would be your assistant reading the same PDF again, which is not an "
                        "independent check")
        try:
            hard = DR.hold_reasons(res, True) or DR.open_unresolved(spec) or pad_table_problems(spec)
            maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0]
            hard = hard or [h for h in (D.joined_to_pad(spec, (res.get("symbol") or {}).get("pins")),
                                        D.thermal_land_missing(spec, maker, url), D.thermal_land_body_sized(spec),
                                        D.body_unread(spec), D.tab_land_unread(spec), D.tht_holes_unread(spec),
                                        D.tht_copper_unread(spec), D.body_on_holes(spec), D.read_hold(res),
                                        D.F.joined(spec) and "leads joined") if h]
            if hard:
                return stay(f"the read of it fails a check ({str(hard[0])[:120]})")
            pkg = fp["source"].rsplit(":", 1)[-1]
            if pkg not in SP.packages():
                return stay("the standard land's package is not in the checked table")
            c = CC.critical(spec)
            tb = CC.compare(c, CC.critical(SP.spec(pkg)), "table")
            need = ["body_length", "body_width"] + (["ep_length", "ep_width"] if c.get("has_ep") else [])
            if tb["disagreed"] or not set(need) <= set(tb["agreed"]):
                said = "; ".join(f"{CC.LABEL.get(d['field'], d['field'])}: read {d['first']}, {pkg} {d['second']}"
                                 for d in tb["disagreed"][:2]) or \
                    "no " + ", ".join(CC.LABEL.get(k, k) for k in need if k not in tb["agreed"]) + " to compare"
                return stay(f"the read's package is not shown to be the standard land's ({said[:200]})")
            text, _ = F.build(spec, RU.density_for(spec, self.rules))
            theirs = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
        except Exception as e:
            return stay(f"the read of it does not build ({type(e).__name__})")
        near, how = near_standard(text, theirs)
        if not near:
            return stay(f"it is not the standard land's package ({how})")
        # decision of 2026-12-01 (review 2026-11-25, R3): the maker's pads must cover each lead's foot by the package
        # table's numbers, or the land drawing's own printed numbers must confirm the read's land; else KiCad's stays
        try:
            cov, chow = covers_foot(text, SP.spec(pkg), theirs)
        except Exception as e:                        # a check that breaks keeps the standard land
            cov, chow = False, f"the check failed ({type(e).__name__})"
        if not cov:
            printed = CC.land_printed(job, res)
            if not (printed and printed.get("status") == "agreed"):
                return stay(f"its pads are not shown to cover the leads ({chow})")
            chow = f"{printed.get('against')} confirm the read's land"
        try:
            rec = CC.land_second(rd, job, res, text, (res["sidecar"].get("route") or {}).get("model") or job.get("model")
                                 or getattr(rd, "model", None))
        except D.AssistantPending as e:
            return owed(e)
        except Exception as e:
            return stay(f"its second read failed ({type(e).__name__})")
        if rec.get("status") == "unchecked" and "waiting for your assistant" in str(rec.get("why") or ""):
            return owed(rec["why"])
        pins_off = [d for d in rec.get("disagreed") or () if isinstance(d, dict)
                    and str(d.get("field") or "") in ("pins", "pin_names", "pin_count", "pin_positions")]
        if pins_off:                                  # review 2026-11-25 (r1 F4): the second read disagrees on the
            said = "; ".join(f"{d.get('field')}: read {d.get('first')}, second read {d.get('second')}"   # pins: what
                             for d in pins_off[:2])   # any other read's disagreeing cross-check does, a hold
            st["verify"].append(f"maker land: a second read of the datasheet disagrees on the pins ({said[:200]}): "
                                "check the symbol and the pads against the datasheet")
            return stay("its second read disagrees on the pins")
        if rec.get("via") == "assistant" or rec.get("same_pages"):   # decision of 2026-12-01 (review 2026-11-25, D4)
            return stay("its second read is your assistant reading the same PDF again, which is not an independent check")
        if rec.get("status") != "agreed" or "pads" not in (rec.get("agreed") or ()):
            said = "; ".join(f"{d.get('field')}: read {d.get('first')}, second read {d.get('second')}"
                             for d in (rec.get("disagreed") or ())[:2]) or rec.get("why") or "it gave no pad to compare"
            return stay(f"a second read did not confirm it pad by pad ({str(said)[:200]})")
        if rec.get("tie_breaks") or rec.get("embedded_instructions") or rec.get("doubts"):   # what holds any other read
            return stay("its second read " + ("set a difference aside" if rec.get("tie_breaks") else       # (UNSURE_READ)
                                              "found instruction-like text in the PDF" if rec.get("embedded_instructions")
                                              else "doubts itself"))
        old, key = fp["source"], str(self.out / fp["file"]) if fp.get("file") else None
        try:
            h = F.dim(spec["height_max"])[2] if spec.get("height_max") else None
        except (KeyError, TypeError, ValueError):
            h = None
        mine = bool(key) and fp.get("by") == st["name"] and self.written.get(key) is fp \
            and key.casefold() not in getattr(self, "shared_fp", ())
        # this part's own file, written a moment ago and shared by no one: the land takes its name. A file a later
        # part shares (a batch builds the reads after every other part) keeps the standard land for that part
        was = dict(self.written)
        kdir = getattr(self, "models", None) and Path(self.models) / "KiCad"
        there = set(kdir.iterdir()) if kdir and kdir.is_dir() else set()
        saved = {q: q.read_bytes() for q in (self.out / fp["kicad_mod"], Path(key)) if q.is_file()} if mine else {}
        if mine:
            self.written.pop(key, None)
        st["footprint"] = None
        try:
            self.put_fp(st, text, fp_name, f"datasheet:{url}", None, h, "datasheet height_max" if h else "", spec)
        except Exception as e:                        # nothing half done: every file and record as it was
            st["footprint"] = fp
            for k in [k for k in self.written if k not in was]:
                new = self.written.pop(k)
                for q in (Path(k), self.out / str(new.get("kicad_mod") or "?")):
                    if q not in saved and q.is_file():
                        q.unlink()
            self.written.update(was)
            for q in (set(kdir.iterdir()) if kdir and kdir.is_dir() else set()) - there:   # a file with no record yet
                if q not in saved and q.is_file():
                    q.unlink()
            for q, data in saved.items():
                try:
                    q.write_bytes(data)
                except OSError:
                    pass
            return stay(f"it could not be written ({type(e).__name__})")
        st["maker_land_from"] = fp                    # the clash checks still read the standard land it replaced
        st["tried"].append(f"maker land: the datasheet's own land replaces {old} ({how}; {chow}; a second read gives "
                           "every pad the same place and size)")
        return {"mode": CC.mode_of(rd.cfg), "status": "agreed", "checks": [rec], "pins": CC.pins_status([rec])}

    @staticmethod
    def note_read_package(st, spec, url):
        """The package the land just built from the datasheet read is, and the PDF it was read from, for
        package_unconfirmed: the read was told the BOM's package, so something else must name it too."""
        from . import package_text as PX
        try:
            st["read_package"], st["read_from"] = PX.read_shape(spec), url
        except Exception:                             # noqa: BLE001 -- not known: nothing the sheet says confirms it
            st["read_package"], st["read_from"] = None, url

    def put_datasheet(self, st, res, job, fp_name, sym_name, how=""):
        pdf = res["sidecar"].get("pdf") or {}        # the link read (the next one when the API could not fetch the first)
        url, where = pdf.get("url") or job["url"], pdf.get("where") or job["where"]
        # what the look at the drawing is asked with: this very PDF, and the package the BOM or the part search gave
        self.__dict__.setdefault("_read_job", {})[st["name"]] = {"data": job.get("data"), "part": job.get("part"), "name": st["name"],
                                                                 "url": url, "package": job.get("package") or job.get("search_package"),
                                                                 "cited_pages": cited_pages(res)}
        self.reading(st)                              # read: no refused-download advice left
        from . import fp_edit as FE                   # hand edits of this part's pad table (ecadlib fp-edit)
        try:
            saved = FE.load(self.out)
        except FE.DamagedEdits as e:                  # the person's edits of this part are not known: not built as
            saved = {}                                # read without them (a rename they made would be left out)
            why = f"check: {e}"
            st["verify"].append(why)
            st["review"].append(why)
        edit = FE.for_part(saved, st.get("name"), job.get("name"), job["part"])
        if edit:
            st["edit"] = FE.stamp(edit)               # built with this one: a later edit builds the part again (run)
        other = FE.other_read(edit, res)
        if other and FE.applied(FE.apply(edit, res)[1]):   # an edit of another read is not used, and a person says what
            st["verify"].append(other)                # holds now (one that would change nothing only leaves its note)
            st["review"].append(other)
            edit = None
        res, edited = FE.apply(edit, res)
        if edited:
            st["tried"].extend(edited)
            st["review"].extend(edited)
        self.note_read_pins(st, D.read_pin_numbers(res), D.read_pin_groups(res))   # if this read is held, EasyEDA's
        #                            land asked after it must have a pad for each (easyeda_land; FDMT800100DC, 2026-12-08)
        from . import stdparts as SP
        if st.get("alternate"):                       # a variant's alternate: the package its own datasheet names
            try:
                known = list(res["sidecar"].get("package_from_pdf") or [])
                st["alt_read_package"] = SP.identify(res["spec"], known[0] if len(known) == 1 else None)[0]
            except Exception:                         # a read stdparts cannot judge names nothing
                st["alt_read_package"] = None
        st["read_name"] = str(res["spec"].get("name") or "")      # what the read calls the package (_thermal_pad_missing)
        try:
            st["read_land"] = SP.identify(res["spec"])[0]     # the checked land the read's own numbers name, whichever
        except Exception:                             # noqa: BLE001 -- they name none      # source built one
            st["read_land"] = None
        other = [r for r in res["needs_review"] if r.startswith("datasheet from your folder:")]   # another file's PDF
        st["review"].extend(other)
        st["verify"].extend(other)                    # its own hold reason: a person confirms this PDF is this part's
        if not edited and (self.round_lamp(st, res, job, fp_name, sym_name) or    # (never a strip's outline for a round lamp)
                           self.plain_diode(st, res, job, fp_name, sym_name)):
            return
        got = []
        own = self.maker_land(st, res, job, fp_name, url)   # the maker's own land in place of a standard table's
        if own:
            self.note_read_package(st, res["spec"], url)
            res = dict(res, cross_check=own)
            got.append("footprint")
        table = ordering_says(job.get("facts"), job["part"])   # the PDF's own ordering table, for package_clash
        if table:
            st["ordering"] = table
        fp = st.get("footprint") or {}
        if str(fp.get("source") or "").startswith(("kicad:", "standard:")) and fp.get("kicad_mod"):
            try:                                      # the land another source picked against this part's own read
                clash = read_land_clash(res["spec"], (self.out / fp["kicad_mod"]).read_text(encoding="utf-8"),
                                        str((st.get("maker_land_from") or fp).get("source")).split(":")[-1],
                                        printed_pitch(res))
            except Exception as e:                    # noqa: BLE001 -- a check that cannot run holds the part
                clash = f"check: the read-against-land check could not run ({type(e).__name__}): check the part by hand"
            if clash and clash not in st["verify"]:
                st["verify"].append(clash)
                st["review"].append(clash)

        generic = {}                                  # a fuse's two-pin symbol, in place of a pin list it never has

        def need_pins(land=None):                     # EPM240F100: the handbook has no pinout; checked before anything
            if st["symbol"] or (res.get("symbol") or {}).get("pins") or generic:   # is written, after the footprint's holds
                return
            sym = two_pad_symbol(job, res, land) if land is not None else None   # land: the read's own, about to be written
            if sym:                                   # 0451002.MRL: a fuse's datasheet numbers no pins; the generic Fuse
                generic.update(key=sym[0], why=sym[1])   # symbol on its two separate pads, 1 and 2
                return
            raise D.DatasheetError("no symbol: the datasheet read gives no pin list for this part (the PDF may leave "
                                   "the pinout to a separate document), so it is held rather than built without its pins")
        maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0]
        # a through-hole part's own KiCad land, found without the read and confirmed by the read's holes: used as it
        # is, before anything is built from the read's numbers (a person's fp-edit of the pad table is built instead)
        adopted = not st["footprint"] and not edited and self.kicad_land_adopted(st, res, job, fp_name, sym_name)
        std = self.standard_land(res["spec"], res["sidecar"].get("package_from_pdf"), maker) if not st["footprint"] else None
        settled = (res.get("cross_check") or {}).get("standard")
        if settled and not st["footprint"]:           # the read gave this table package's sizes the other way round
            std = (settled, "the cross-check", "the read gave its length and width the other way round (crosscheck."
                   "_settle_turn)")
        if not st["footprint"] and not (res["spec"].get("land") or res["spec"].get("pad_table")) and \
                res["sidecar"].get("pullback_pages") and res["spec"].get("package_type") == "qfn":
            # neither IPC pads from the body nor the table's lands (none is a pull-back land) fit terminals that stop
            # short of the edge (AS5055A, held-out test 2026-11-13: KiCad's QFN-16 _PullBack, ours 0.175 mm off)
            pages = ", ".join(map(str, res["sidecar"]["pullback_pages"][:4]))
            raise D.DatasheetError(f"land: the drawing's terminals are pulled back from the package edge (page {pages}) "
                                   "and the datasheet prints no recommended land; pads from the body would reach past "
                                   "them, so the part is held (save the maker's land or pick a pull-back footprint)")
        rescued = None                                # the DIP rescue's land (dip_land), said so in the review
        # an in-line bridge whose datasheet prints its case and no copper: KiCad's land for the case, the read's pins
        # numbered as KiCad numbers it (never under another source's symbol, whose numbers this cannot change)
        bridge = None if std or st["footprint"] or st["symbol"] or edited else self.bridge_land(res, job)
        if bridge:
            std, ren = bridge[:3], bridge[3]
            res = dict(res, spec={k: v for k, v in res["spec"].items() if k != "pad_table"},   # (the read's guessed
                       symbol=dict(res["symbol"], pins=sorted(                                  # pads go)
                           (dict(q, num=ren.get(str(q["num"]), q["num"])) for q in res["symbol"]["pins"]),
                           key=lambda q: int(q["num"]))))
        if not std and not st["footprint"] and not (res["spec"].get("land") or res["spec"].get("pad_table")):
            # DPAK / D2PAK / SOT-223: the IPC tab is the exposed tab only
            tab, found = SP.identify_tab(res["spec"], [(q["num"], q["name"]) for q in (res.get("symbol") or {}).get("pins") or []],
                                         job.get("package"))
            rescued = None if tab else self.dip_land(res, job)
            if tab:
                std = (tab, found, "a tab land runs under the body, where the IPC tab built from the read covers only "
                       "the exposed tab, and the datasheet gives no land of its own")
            elif rescued:                             # a plain DIP the datasheet draws nowhere: KiCad's DIP land
                std = rescued
            elif not st["footprint"]:
                known = list(res["sidecar"].get("package_from_pdf") or [])
                _, why_not = SP.identify(res["spec"], known[0] if len(known) == 1 else None)
                if SP.UNCHECKED_FIT.search(why_not or ""):
                    # a standard package KiCad lands its own way (a maker's land in another document) that the table
                    # cannot vouch for, and the datasheet prints no land: IPC pads from the body would be a guess at
                    # it (held-out test 2026-11-13: AD8231, AS5055A, ADUC816BSZ built 0.1-0.35 mm off KiCad's)
                    raise D.DatasheetError(f"land: the datasheet prints no recommended land, and the read's package "
                                           f"{why_not}; held rather than built from IPC pads that may not be the land "
                                           "the part is made for (save the maker's land drawing or pick a footprint)")
        # (a person's fp-edit settles the holds it is about, below; the symbol's is judged on the edited read: a pad
        # rename that fixes the pin numbers lifts it, a pad-table edit that leaves the channels wrong does not)
        held = None if st["symbol"] else D.read_hold(res, False)
        if held:                                      # the read's symbol still fails a check that wires it wrong
            raise D.DatasheetError(held)
        if not st["footprint"]:                       # before any land choice: a table land never replaces these holds
            maker = st.get("maker") or (st.get("found", {}).get("manufacturer") or ("",))[0]
            # a DIP whose holes the datasheet doesn't print gets KiCad's (below): the body is checked against those
            # pads, as a read that gives no size at all cannot be laid out (independent review 2026-12-09)
            dip = D.standard_dip_holes(res["spec"])
            joined = D.joined_to_pad(res["spec"], (res.get("symbol") or {}).get("pins")) or \
                D.thermal_land_missing(res["spec"], maker, url) or D.thermal_land_body_sized(res["spec"]) or \
                D.body_unread(res["spec"]) or \
                (None if std else D.tab_land_unread(res["spec"])) or D.tht_holes_unread(res["spec"]) or \
                D.body_on_holes(dip or res["spec"]) or \
                D.dip_land_unread(res["spec"], res["sidecar"].get("land_pages"))   # (a checked standard land carries
            if joined:                                # its own tab land) leads merged with the pad, a TI thermal land not
                raise D.DatasheetError(joined)        # read or too small, no housing to draw, half a maker's land, guessed
            #                                           holes, a land printed that a blank DIP read missed
            if dip:                                   # a DIP whose holes the datasheet doesn't print: KiCad's, not a guess
                res = dict(res, spec=dip)
                st["review"].append("DIP holes: the datasheet prints no hole size, so KiCad's DIP hole and pad (0.8 mm / "
                                    "1.6 mm) were used in place of the read's; check the maker's recommended hole")
            if std and std[2] == "the datasheet gives no land of its own" and \
                    D.land_unread(res["spec"], res["sidecar"].get("land_pages")):   # standard_land auto: say why truly
                pages = ", ".join(map(str, res["sidecar"]["land_pages"][:4]))
                std = (std[0], std[1], f"the datasheet prints its own land (page {pages}) but the read did not return it")
            unread = None if std else D.land_unread(res["spec"], res["sidecar"].get("land_pages"))
            if unread:                                # the maker's land is printed but was not read: IPC pads from the
                known = list(res["sidecar"].get("package_from_pdf") or [])   # body would differ from it
                pkg, found = SP.identify(res["spec"], known[0] if len(known) == 1 else None)
                if not pkg:                           # no checked package either: nothing to build that is not a guess
                    raise D.DatasheetError(unread)
                pages = ", ".join(map(str, res["sidecar"]["land_pages"][:4]))
                std = (pkg, found, f"the datasheet prints its own land (page {pages}) but the read did not return it")
            noted = None if std else D.land_noted_unread(res["spec"], res["sidecar"].get("notes"))
            if noted:                                 # the same, the land known from the read's own note only
                known = list(res["sidecar"].get("package_from_pdf") or [])
                pkg, found = SP.identify(res["spec"], known[0] if len(known) == 1 else None)
                if not pkg:
                    raise D.DatasheetError(noted)
                std = (pkg, found, "the read gives the maker's land only in its notes")
        jn = std and not st["footprint"] and D.F.joined(res["spec"])   # leads merged into the pad by the maker's land:
        if jn:
            st["review"].append(f"joined_pins: pins {','.join(jn[1])} and the exposed pad are one pad on the maker's land; "
                                "that merged pad is built, not the standard table's separate pads, so the footprint "
                                "matches the symbol's one pin for it")
            std = None                                # a table's separate pads would leave the merged symbol pin bare
        if std and not st["footprint"] and not SP.sides_fit(res["spec"], std[0]):
            raise D.DatasheetError(f"pin sides: the read's pins per side differ from the standard package {std[0]}'s "
                                   "rows, so its land would put pads where the part has none (check pin_sides against "
                                   "the pin figure)")
        if std:                                       # the read named a checked package: its land, not the read's pads
            pkg, found, why = std
            stub = SP.stub_unconfirmed(res["spec"], pkg, [(q["num"], q["name"]) for q in (res.get("symbol") or {}).get(
                "pins") or []], job.get("package"))
            if stub:                                  # a middle lead taken as cut under the tab on the BOM's count: built,
                st["verify"].append(stub)             # released only when the datasheet's own words name the two-lead
                #                                       package and the drawing places no lead there
            ren = SP.tab_renumber(res["spec"], pkg, [(q["num"], q["name"]) for q in (res.get("symbol") or {}).get("pins") or []])
            sp = SP.spec_renumbered(pkg, ren)
            res = drop_joined_tab(res, sp, st)
            text, _ = SP.build_renumbered(pkg, ren, RU.density_for(sp, self.rules))
            if ren:                                   # a cut N.C. lead's number on the table's tab (BD33FC0FP)
                (old, new), = ren.items()
                st["review"].append(f"tab: the datasheet numbers the tab {new}, and lead {old} is cut (N.C.); the land "
                                    f"numbers the tab {old}, so it was numbered {new} (check the pin table)")
                sym = res.get("symbol") or {}             # the cut lead has no pad: its N.C. pin leaves the symbol, as
                if not st["symbol"] and any(str(q["num"]) == old for q in sym.get("pins") or []):   # KiCad's does
                    res = dict(res, symbol=dict(sym, pins=[q for q in sym["pins"] if str(q["num"]) != old]))
                    st["review"].append(f"symbol: pin {old} (N.C., the cut lead) left out: it has no lead and no pad")
            hs = res["spec"].get("height_max") and "datasheet height_max" or sp.get("height_max") and "standard package table"
            h = F.dim((res["spec"] if hs == "datasheet height_max" else sp)["height_max"])[2] if hs else None   # this part's own height first
            need_pins()                               # (a standard table's land takes no generic symbol here)
            self.put_fp(st, text, fp_name, f"standard:{SP.kicad_ref(pkg)}", None, h, hs or "", sp)
            self.note_read_package(st, sp, url)
            st["alt_own_land"] = bool(st.get("alternate"))   # from the alternate's own read, not the base part's name
            if rescued and pkg == rescued[0]:         # the DIP rescue (dip_land): the BOM's DIP and the printed body
                got.append(f"footprint {SP.kicad_ref(pkg)} (KiCad's plain DIP land)")
                st["review"].append(f"standard land: KiCad's {pkg} ({found}); {why}. Check the part's rows (300 or "
                                    "600 mil) and that it has no lead-form option")
            elif bridge and pkg == bridge[0]:         # KiCad's hole and pad, not the maker's: released like any read,
                case, n, _, size, drill = SP.bridge_case_of(pkg)   # with a note (Oliver 2026-12-08: "Yes, and release them")
                st["bridge_case_read"] = case         # the datasheet names the case, not only the BOM (package_unconfirmed)
                got.append(f"footprint {SP.kicad_ref(pkg)} (KiCad's land for the {case} case)")
                st["review"].append(f"footprint: the datasheet prints no hole or pad size for its {case} case, so KiCad's "
                                    f"{pkg} land was used ({drill:g} mm holes, {size:g} mm pads) and the pins were "
                                    f"numbered as KiCad numbers the case (+ 1, - {n}); check the holes and pads "
                                    "against the maker's recommendation")
            else:
                got.append(f"footprint {SP.kicad_ref(pkg)} (identified from the read)")
                st["review"].append(f"standard land: the datasheet read identified {pkg} ({found}); {why}, so the checked "
                                    f"standard land was used. Check the package code on the drawing is this one")
        elif not st["footprint"]:
            held = D.read_hold(res)                   # built from the read's own numbers: after every rescue (no
            if held and not FE.applied(edited):       # checked land, no settle), a read that still fails a check
                raise D.DatasheetError(held)          # that can build it wrong is held, nothing written
            left = FE.left_open(edit, res) if held else []   # a person's edit that was made: the edited land is built,
            if left:                                  # and what the edit says nothing about holds it (audit REL-11)
                st["verify"].append("footprint: this read still fails a check the saved footprint edit does not settle: "
                                    f"{'; '.join(map(str, left[:3]))[:300]}: compare the land with the datasheet")
            # holes with no printed copper, on no header the rule sizes: KiCad's connector rule would guess the pads
            # (NC3FAAV1-0, 2026-12-09). Only a hole a person confirms (fp-edit hole: KiCad's ring round it, said in
            # its note) settles it; a rename or same-net edit says nothing about the copper (review 2026-12-09)
            copper = None if (edit or {}).get("hole") else D.tht_copper_unread(res["spec"])
            if copper:
                raise D.DatasheetError(copper)
            st["review"].extend(pad_table_problems(res["spec"]))
            from . import ds_route as DR
            if DR.rule_sized_pads(res["spec"]) or DR.ring_sized_pads(res["spec"]):   # holes printed, their
                # pad copper not, whether or not the read said so (review 2026-12-09): KiCad's rule sized
                st["review"].append("footprint: the datasheet prints the holes but no pad size, so the pads were "   # it,
                                    # released like any read, with this note (Oliver 2026-12-08: "Yes, and release them")
                                    "sized by KiCad's connector rule (the hole plus 0.5 mm of copper around it, "
                                    "narrower where the pins are close); check them against the maker's recommended "
                                    "land")
            if res.get("cross_check"):                # built from the read's own numbers: an agreement that compared
                res = dict(res, cross_check=CC.built_from_read(res["cross_check"]))   # not all of them is none (review 2026-11-23, 1.7)
            try:
                text, _ = F.build(res["spec"], RU.density_for(res["spec"], self.rules))
            except (KeyError, TypeError) as e:     # a read that left a needed dimension blank: name it, not KeyError
                noted = D.land_in_notes(res["spec"], res["sidecar"].get("notes"))
                if noted:                          # (another source may build the footprint now: said beside it)
                    st["review"].append(f'footprint: the datasheet read gives the maker\'s recommended land in its notes '
                                        f'only ("{noted}"); compare any footprint used here with that land')
                raise D.DatasheetError(D.no_footprint(res["spec"], e)) from e
            except ValueError as e:                # numbers that don't add up because the read left the drawing's
                unres = res["spec"].get("unresolved") or []   # dimensions blank (BD33FC0FP 2026-10-21: no TO252
                if not unres:                                 # drawing in the PDF): the blanks are the cause
                    raise
                raise D.DatasheetError(f"no footprint: the datasheet read left {', '.join(unres)} unresolved ({e})") from e
            if not edited:                         # the maker's round cut-out in two pads (cut_land), from its own drawing
                text = self.maker_cut(st, res, job, text)
            h = F.dim(res["spec"]["height_max"])[2] if res["spec"].get("height_max") else None
            need_pins(text)
            self.put_fp(st, text, fp_name, f"datasheet:{url}", None, h, "datasheet height_max", res["spec"])
            st["footprint"]["read"] = read_package(res["spec"])      # compared with the line and the search (package_clash)
            self.note_read_package(st, res["spec"], url)
            st["alt_own_land"] = bool(st.get("alternate"))
            got.append("footprint")
        need_pins()
        if not st["symbol"] and generic:              # the symbol KiCad's own fuse lands take (src_standard): pins 1, 2
            text, name = SP.symbol_text(generic["key"], job["part"])
            self.put_kicad_sym(st, [K._find_symbol(sexpr.parse(text), name)], sym_name, fp_name, f"standard:{name}",
                               [("MPN", job["part"])])
            # (not in `got`: the read built the footprint only, and the symbol has no pins of the read's to confirm)
            generic["tried"] = f"datasheet: the generic {name} symbol: {generic['why']}"
            st["review"].append(f"symbol: the generic {name} symbol ({generic['why']})")
            # the read's own lines about the pin list a fuse does not have are answered by the line above
            res = dict(res, needs_review=[r for r in res["needs_review"] if not NO_PIN_LIST.search(str(r))])
        elif not st["symbol"]:
            from . import house_style as HS              # active-low pins in your library's notation ([style])
            sym, renamed = HS.adapt_symbol(res["symbol"], HS.active(self.rules, self.out))
            notes = [f"{len(sym['pins'])} pins grouped by function (ecadlib.symbol_layout)"] \
                if SL.wants_layout(sym["pins"], self.rules) else []
            if renamed:
                notes.append("house style pin names: " + ", ".join(renamed[:6]) + (" ..." if len(renamed) > 6 else ""))
            odd = SL.unknown_types_line(sym["pins"])
            if odd:                                      # drawn passive: never silently
                st["review"].append(f"symbol: {odd}")
                notes.append(odd)
            says = joins_said(res)                       # pins named only by number: the symbol says which are one contact
            if says:
                sym = dict(sym, description=f"{str(sym.get('description') or '').rstrip('. ')}; {says}".lstrip("; "))
            self.put_sym(st, AL.symbol_from_json(dict(sym, name=sym_name, footprint=fp_name), self.rules), f"datasheet:{url}",
                         notes, kicad_types=kicad_only_types(sym["pins"]))
            got.append("symbol")
        rt = res["sidecar"].get("route") or {}
        n_ans = len(rt.get("attempts") or [])
        who = "your assistant (answer.json)" if getattr(self.reader, "assistant", None) else rt.get("model")
        st["tried"].append(f"datasheet reader ({where}{', ' + how if how else ''}): {', '.join(got) or 'nothing needed'}; "
                           f"{len(res['needs_review'])} review items"
                           + (f"; read by {who}" + (f" after {n_ans - 1} earlier answers (see review.md)" if n_ans > 1 else "")
                              if who else ""))
        if generic.get("tried"):
            st["tried"].append(generic["tried"])
        cc = res.get("cross_check")
        if cc and (got or not adopted):               # (KiCad's land and its generic symbol: the cross-check is of a
            st["cross_check"] = cross_check_state(cc)                    # read that nothing was written from)
            if CC.no_answer(cc):                      # asked again by the next runs (second_read_owed)
                st["second_read"] = {"no_answer": 1}
            st["tried"].append(f"cross-check ({cc['mode']}): {cc['status']}: {CC.summary_line(cc)}")
        if url:                                       # (a PDF from the [datasheet] folder of a line with no link has none)
            st["found"].setdefault("datasheet", (url, f"datasheet reader ({where})"))
        said = datasheet_description(res)             # kept apart: used last, only if no source describes the part
        if said:                                      # (a part search's, KiCad's or EasyEDA's text found later wins)
            st["found"]["datasheet_description"] = (said, DS_DESC_SOURCE)
        res = self.series_land_agrees(st, res, job)   # the read's land, checked against KiCad's land for its series
        self.kicad_land_confirmed(st, res, job.get("data"))   # a KiCad land picked by name, checked against the read's land
        st["two_reads_only"] = not pads_proved_elsewhere(st, res.get("cross_check"))
        drawn, missing, whose = {}, [], []            # missing: which half nothing confirmed, for the hold line
        self.land_drawn(st, res, job, got, drawn)     # pads no second source compared, against the maker's drawing
        plain = two_contacts(res, res.get("cross_check"), self.pad_numbers(st)) or \
            either_way_round(res, job, self.pad_numbers(st)) or self.crystal_by_its_land(st, res, job) or \
            (self.plain_symbol(st, res, job, got) if PLAIN_SYMBOL_RELEASE or
             CC.none_named((res.get("cross_check") or {}).get("checks")) else None)
        checked = read_confirmed(res, job, got, drawn=lambda: drawn.setdefault("v", self.drawn_pins(st, res, job)),
                                 plain=plain, missing=missing, doubts=whose)
        if not checked:                               # held on the read: another model reads the same pages, whole
            checked = self.second_model_agrees(st, res, job, got,
                                               lambda: drawn.setdefault("v", self.drawn_pins(st, res, job)),
                                               land_against=drawn.get("land", False))
        unmarked = polarity_unmarked(st.get("symbol"), res, got, self.symbol_pins(st))
        if unmarked:                                  # (said for a part held anyway too: the person who looks must see it)
            st["tried"].append(f"datasheet reader output ({', '.join(got)}) not released: {unmarked}")
            st["verify"].append(f"polarity: {unmarked}")
        turned = checked and "footprint" in got and (mirror_doubt(res, job) or table_doubt(res))
        if turned:                                    # (two reads can copy one bottom view alike)
            st["tried"].append(f"datasheet reader output ({', '.join(got)}) not released: {turned}")
            checked = None
            missing.append(("way the pins run", str(turned)[:200]))
        v = drawn.get("v") or {}
        if v.get("status") in ("disagreed", "waiting", "unchecked") and v.get("why"):
            line = f"pinout drawing: {v['status']}: {v['why']}"
            st["tried"].append(line)
            if v["status"] == "disagreed":
                st["review"].append(line)
        if checked and unmarked:                      # confirmed but for its polarity: that line holds it, said once
            st["review"].extend(f"datasheet read: {r}" for r in res["needs_review"])
        elif checked:                                 # an independent source agrees: released with no person's look
            st["tried"].append(f"datasheet reader output ({', '.join(got)}) confirmed: {checked}")
            if AGREEING in checked:                   # or your assistant's two agreeing reads: released, flagged
                st["review"].append(f"datasheet read: {AGREEING_FLAG}")
                if st.get("cross_check"):             # and the plan records it: item["cross_check"]["released_on"]
                    st["cross_check"]["released_on"] = "agreeing reads"
            st["review"].extend(f"datasheet read: {r}" for r in res["needs_review"])
        elif adopted and not got:                     # KiCad's own land and its generic symbol: nothing of the read
            # was written, so nothing of it is left to compare; its notes stay for a person to see (they hold nothing;
            # a note that some value has no source stopped the land being used at all: kicad_land_adopted)
            st["review"].extend(f"datasheet read: {r}" for r in res["needs_review"])
        else:
            had = len(st["verify"])
            st["verify"].append(f"datasheet reader output ({', '.join(got)}): compare with {url or where}; "
                                "see datasheet/*.review.md"
                                + (f" ({len(res['needs_review'])} items flagged)" if res["needs_review"] else "")
                                + to_check(missing))
            filed = [str(r) for r in res.get("needs_review") or () if pinout_file(r)]
            doubted = [str(r) for r in res.get("needs_review") or () if HL.code_of(r) in HL.DOUBTED
                       and (HL.code_of(r) != "ds.pads_doubted" or "footprint" in got)]
            unsure = [str(r) for r in res.get("needs_review") or ()
                      if not_this_part(r) and not WORD_ONLY.search(str(r)) and str(r) not in filed
                      and HL.code_of(r) not in HL.DOUBTED]
            for line in (*doubted[:1], *filter(None, [land_drawing_off(res, got)])):
                st["verify"].append(f"datasheet: {line}")   # in the read's or the drawing's own words: a person settles it at a glance
            if unsure or whose:                       # review 2026-11-25 (r1 F2): a PDF that may be another part's is a
                st["verify"].append(f"datasheet: a person confirms the PDF read is this part's ({(unsure + whose)[0][:300]})")
                # person's to confirm, never the opt-in AI hold reviewer's (its LOOKS reads the line above only)
            if filed:                                 # the symbol's pins are the maker's pin-out file's: a person
                st["verify"].append(f"datasheet: {filed[0]}")   # checks them against the file (the whole line: its
                #                                                 message reads the link and the fix from it)
            if getattr(self.reader, "assistant", None) is not None or res["sidecar"].get("via") == "assistant" \
                    or v.get("via") == "assistant" or any(CC._assistant(c) for c in (cc or {}).get("checks") or ()):
                # review 2026-12-06 (R4): the AI hold reviewer is your assistant too. A read it made, or checked with
                # its own second look, is not its to pass a third time (decision 2026-12-01: not independent of itself)
                st["verify"].append(ASSISTANT_READ + " (your assistant read it, so its own review is not an "
                                    "independent check)")
            but_for = not (unmarked or turned) and (cc or {}).get("but_for_package")
            why = but_for and read_confirmed(dict(res, cross_check=dict(cc, **but_for)), job, got, plain=plain)
            if why:                                   # (line_clashes: package_asked_once)
                st["package_asked"] = {"verify": st["verify"][had:], "review": [
                    *([f"datasheet read: {AGREEING_FLAG}"] if AGREEING in why else []),
                    *(f"datasheet read: {r}" for r in res["needs_review"])]}

    def maker_cut(self, st, res, job, text):
        """The two pads just built, with the round cut-out the datasheet draws in them (cut_land); else as they are."""
        from . import cut_land as CU
        try:
            got = CU.printed(job.get("data"), res["spec"], land_pages(res))
            done = got and CU.cut(text, got[0])
        except Exception as e:                        # noqa: BLE001 -- plain pads stay held by the drawing's radius
            st["tried"].append(f"cut-out pads: the check could not run ({type(e).__name__})")
            return text
        if not done:
            return text
        st["review"].append(f"footprint: the maker's land (page {got[1]}) cuts a circle of R {got[0]:g} mm about its centre out "
                            "of both pads; the pads were built with it (custom pads in KiCad, regions in Altium)")
        return done

    def second_model_agrees(self, st, res, job, got, drawn=None, land_against=False):
        """Why a held read may be released: [datasheet] second_model built the same part from the same pages and neither
        read says it guessed (Reader.second_opinion), and second_release = "release". Else None; what the second model
        said is in the plan's record either way. It stands in for a source that says nothing, never against one: not
        when the PDF's own text, or its pinout drawing (drawn(), looked at when the text says nothing), names the pins
        otherwise or is still waiting, nor when the cross-check disagreed, not when the PDF or its drawing
        may not be this part's, and not for a footprint other than the one the two reads agree on."""
        ask = getattr(self.reader, "second_opinion", None)
        if ask is None or not (self.reader.cfg.get("second_model") or "").strip() or unsure_items(res, got) or \
                land_drawing_off(res, got):            # (the drawing's printed numbers say otherwise)
            return None
        if read_doubted(res.get("cross_check"), job):
            return None
        if CC.pads_read(res.get("spec")) and self.drawing_check_off() and (CC.critical(res["spec"])["view_open"] or CC.ends_open(res)):
            st["tried"].append("second model: not asked, two reads can take the pad numbers from the same view from below")
            return None
        if land_against:
            st["tried"].append("second model: not asked, the maker's pad drawing does not agree with the read")
            return None
        against = lambda x: x.get("status") in ("disagreed", "waiting") or x.get("doubt") or x.get("sister")
        said = pins_in_text(res, job)
        contrary = "the PDF's text" if against(said) else None
        if not contrary and "symbol" in got and drawn is not None and said.get("status") != "agreed" and against(drawn() or {}):
            contrary = "the pinout drawing"
        if contrary:
            st["tried"].append(f"second model: not asked, {contrary} does not agree with the read")
            return None
        half = "symbol" not in got or not any(g.startswith("footprint") for g in got)
        try:
            v = ask(job, res, half)
        except Exception as e:                        # noqa: BLE001 -- a check that breaks never releases a part
            v = {"status": "unchecked", "model": "", "why": [f"the check failed ({type(e).__name__}: {str(e)[:120]})"]}
        if not v:
            return None
        why = "; ".join(v["why"])[:300]
        if v["status"] == "agreed" and any(g.startswith("footprint") for g in got):   # what went out is what was read
            from . import stdparts as SP, two_reads as TR
            src, land = str((st.get("footprint") or {}).get("source") or ""), st.get("land_text")
            named = v.get("package") and src == f"standard:{SP.kicad_ref(v['package'])}"
            if not named and (not land or TR.same_copper(land, v["land"])):
                v, why = dict(v, status="unchecked"), "the footprint built is not the one both reads give"
        st["tried"].append(f"second model ({v['model'] or 'none'}): {v['status']}: {why}")
        if v["status"] == "agreed" and self.reader.cfg.get("second_release") == "release":
            return v["why"][0]
        return None

    def land_drawn(self, st, res, job, got, drawn):
        """A read whose own pads are all that waits for a second source: the maker's printed land, copied by a separate
        look that was told nothing of the read, is one (drawing_check: every pad's place and size, and how many). When it
        is the copper built, the cross-check record says so and the read is released like any the cross-check agreed with.
        Not asked where it could not settle the part: another difference or doubt stands, the symbol waits anyway, or the
        read placed its pads one by one (or not as many on every side) and nothing compared which number each pad has. Where a
        second read did, and all that is open is from which side both saw the numbers (crosscheck.mirror_matters), the look's own
        copy of the printed numbers, with the view they are in, says so."""
        from . import drawing_check as DC, kicad_land_check as KL
        cc, fp = res.get("cross_check") or {}, st.get("footprint") or {}
        rd = getattr(self, "reader", None)
        st["pads_listed"] = CC.pads_read(res.get("spec"))     # (for kicad_land_drawn too: their numbers are the read's own)
        st["pads_ends"], st["pads_sided"] = CC.ends_open(res), CC.one_sided(res)
        st.pop("land_witness", None)
        if fp.get("kicad_mod"):                       # (and what a source that is no read said of these very pads)
            from . import kicad_land_check as KL
            seen = KL.witness(cc, two_contacts(res, cc, self.pad_numbers(st)))
            if seen:
                st["land_witness"] = dict(seen, land=KL.land_print((self.out / fp["kicad_mod"]).read_text(encoding="utf-8"), ""))
        if "footprint" not in got or not fp.get("kicad_mod") or cc.get("status") not in ("self-checked", "unchecked") or cc.get("agreeing_reads") \
                or read_doubted(cc, job) or st.get("verify") or rd is None \
                or not str(fp.get("source") or "").startswith("datasheet:") or self.drawing_check_off():
            return                                    # (a drawing found by web search: the look cannot tell whose it is either)
        first = CC.critical(res["spec"])
        uneven = DC._uneven(DC.pads_of((self.out / fp["kicad_mod"]).read_text(encoding="utf-8")))   # 6 + 4 pads a side read as 4 + 6 is
        # the same copper turned, every number on another pad (KiCad thread, 2026-12-22)
        numbers = bool(cc.get("numbers_left"))
        if not numbers and (uneven or first.get("rows_given") or first.get("sides") or first.get("pads_read")) and not any(
                "pin_positions" in (c.get("agreed") or ()) for c in cc.get("checks") or ()):
            return
        fine = dict(res, cross_check=dict(cc, status="agreed", checks=[]))
        if not read_confirmed(fine, job, got, drawn=lambda: drawn.setdefault("v", self.drawn_pins(st, res, job)),
                              plain=self.plain_symbol(st, res, job, got) if PLAIN_SYMBOL_RELEASE else None):
            return
        try:
            look = rd.drawings(dict(job, cited_pages=cited_pages(res)), job.get("package") or job.get("search_package"))
        except D.DatasheetError as e:                 # no answer: the part waits as it did
            st["tried"].append(f"pad drawing: {str(e)[:200]}")
            return
        if look["status"] != "read":                  # (a request to your assistant is named: its answer builds the part again)
            st["tried"].append(f"pad drawing: {look['why']}")
            return
        text = (self.out / fp["kicad_mod"]).read_text(encoding="utf-8")
        v = DC.verdict(DC.pads_of(text), look, bare=DC.pegs(text), ends=st["pads_ends"], sided=st["pads_sided"])
        if "differs" in (v["status"], v.get("land"), v.get("numbers")) or v["status"] == "maker" and (v.get("turned") or not v["own"]):
            drawn["land"] = True                      # it speaks against the read: no second model settles that (second_model_agrees)
        if numbers and v["status"] == "leads" and KL.judge_read(v, True)[0] == KL.FITS:
            v = dict(v, status="maker")               # (the second read copied the land; the outline prints the numbers)
        if v["status"] == "maker" and not v["own"]:    # the read may have taken the very same wrong drawing, or count
            v = dict(v, status="maker", why=["the pages do not say that this drawing, with this many pads, is this part's alone"])
            st["tried"].append(f"pad drawing: {v['why'][0]}")
        elif v["status"] == "maker" and (v.get("numbers") == "differs" or st["pads_listed"] and v.get("numbers") != "match"
                                         and (v.get("pads") != 2 or v.get("ends"))):
            st["tried"].append("pad drawing: the pads fit, but " + (
                "the drawing prints other numbers at them" if v["numbers"] == "differs" else
                "it prints too few numbers to check which number belongs to which pad"))
        elif v["status"] == "maker" and v.get("pegs"):
            st["tried"].append("pad drawing: the pads fit, but where the locating holes go was not compared")
        elif v["status"] == "maker" and v.get("turned"):
            st["tried"].append("pad drawing: the pads fit only with the drawing turned, and its sides are not alike")
        elif v["status"] == "maker" and (look.get("via") == "assistant" or getattr(rd, "assistant", None) is not None):    # the same assistant twice is no second source: as
            if CC.reads_mode(getattr(rd, "cfg", None)) == "release":       # its second read, released flagged or not at all
                res["cross_check"] = dict(cc, land="drawing", agreeing_reads=CC.AGREEING_READS, reads_release=True)
                st["cross_check"] = cross_check_state(res["cross_check"])
            else:
                st["tried"].append("pad drawing: your assistant's look agrees, and it made the read too: a person looks "
                                   "([datasheet] agreeing_reads = \"hold\")")
        elif v["status"] == "maker":
            cc = {k: x for k, x in cc.items() if k != "uncompared"} if numbers else cc
            where = f"the maker's printed land on PDF page {v['page']}" if v.get("page") else "the maker's printed land"
            res["cross_check"] = dict(cc, status="agreed", land="drawing", checks=[*(cc.get("checks") or ()), {
                "source": "land drawing", "against": f"{where} (a separate look at the drawing: every pad's place and size)",
                "status": "agreed", "compared": ["pads"], "agreed": ["pads"], "disagreed": [], "not_compared": []}])
            st["cross_check"] = cross_check_state(res["cross_check"])
        else:
            st["tried"].append(f"pad drawing: {v['status']}: {'; '.join(v['why'])[:200]}")

    def drawn_pins(self, st, res, job):
        """The pinout drawing's verdict on the read's symbol (ecadlib.pin_drawing), for a PDF whose text layer has no pin
        table that names its pins."""
        from . import pin_drawing as PD
        sym = res.get("symbol") or {}
        text = " ".join(str(x or "") for x in (job.get("search_description"), (st.get("found", {}).get("description") or ("",))[0],
                                               (st.get("names") or ["", "", ""])[2]))
        if not text.strip():
            text = str(sym.get("description") or "")
        packages = [str(x or "") for x in (job.get("package"), job.get("search_package"), (res.get("spec") or {}).get("name"),
                                            (st.get("footprint") or {}).get("name"))]
        try:
            return PD.confirm(self.reader, job, res, PD.kind_of(text), packages)
        except D.AssistantPending as e:
            return {"status": "waiting", "why": str(e)}
        except Exception as e:                         # a check that breaks never releases a part: it stays held
            return {"status": "unchecked", "why": f"the pinout drawing check failed ({type(e).__name__}: {str(e)[:120]})"}


def read_doubted(cc, job=None):
    """Does something the cross-check knows speak against a read, or against its drawing being this part's? Then nothing read from
    the same pages again settles it: another package in the BOM, a check that disagreed, a drawing found by web search."""
    cc = cc or {}
    return bool(cc.get("status") == "disagreed" or cc.get("package_doubt") or cc.get("pins") == "disagreed"
                or any(c.get("status") == "disagreed" or str(c.get("same_pages") or "").startswith("web search") for c in cc.get("checks") or ())
                or any(o.get("code") == "web search" for o in ((job or {}).get("prov") or {}).get("outline") or ()))


def two_pad_said(item, ln, row, mpn=""):
    """'Fuse' / 'Polyfuse' when the BOM line's designators AND the part search's own description both call the part a
    plain two-terminal fuse (stdparts.fuse_part: never a holder, clip, block, cover or kit, never the read's word),
    else None. A fuse has no pin list by nature; this is what lets its datasheet read take the generic symbol
    (two_pad_symbol) and have its two unnumbered pads numbered (datasheet.number_two_pads)."""
    from . import stdparts as SP
    item, ln, row = item or {}, ln or {}, row or {}
    if not str(mpn or "").strip() or "MPN mismatch" in str(row.get("notes") or ""):
        return None                                   # no part number, or the part search answered for another one
    return SP.fuse_part(ln.get("designator"), row.get("src_description"), row.get("src_package"),
                        (item.get("description"), ln.get("description"), ln.get("value")), mpn)[0]


TWO_PAD_SYMBOLS = ("Fuse", "Polyfuse")           # stdparts.SYMBOLS: two passive pins, 1 and 2, either way round
# the read's own lines about a pin list a fuse does not have: said once, as what was done, when the generic symbol is used
NO_PIN_LIST = re.compile(r"pin count: drawing says 2, pin table has 0$|symbol: pins missing \['1', '2'\] \(expected 1\.\.2\)$|"
                         r"pin_count missing: pin numbers not checked$|"
                         r"symbol: footprint pads with no pin \['1', '2'\] \(check the pad numbers against the pin table\)$")


def bare_two(res):
    """Does the read list exactly the pins 1 and 2, each passive and named by nothing but its own number? That is the
    reader's way to write 'two pads, no names'; a name of any other kind is a pin list."""
    pins = (res.get("symbol") or {}).get("pins") or ()
    return sorted(str(q.get("num")) for q in pins) == ["1", "2"] and all(
        str(q.get("name") or "").strip() in ("", "~", str(q["num"])) and str(q.get("type") or "passive") == "passive" for q in pins)


# a part search's whole description of a switch with one normally open or closed contact ('SWITCH TACTILE SPST-NO 0.05A
# 12V'), and of a piezo sounder ('BUZZER PIEZO 3V 16X16MM SMD'): nothing else may stand in it
ONE_SWITCH = re.compile(r"SWITCH TACT(?:ILE)? SPST-N[OC](?: [\d.]+M?A)?(?: [\d.]+V)?")
PIEZO_SOUNDER = re.compile(r"BUZZER PIEZO(?: [\d.]+V)?(?: [\d.X]+MM)?(?: SMD| SMT| T/H)?")


# words of a sheet that give one end of a part another meaning than the other's: a lamp in a switch, a marked piezo element
ENDS_SAID = re.compile(r"\b(?:polarit\w*|polari[sz]ed|(?:positive|negative) (?:terminal|electrode|pole|side|pin|pad|lead)|anode|cathode|leds?|neon|indicator|lamps?|lighted|"
                       r"illuminat\w*|back-?li(?:ght|t)\w*)\b|\([+\u2212-]\)")


def either_way_round(res, job, pads):
    """The two-pin, numbers-only symbol of a part whose two terminals may be swapped -> the reason, or None. The pads are
    exactly 1 and 2, the read lists 1 and 2 with no names, joins nothing and marks no polarity anywhere (polarity_marks),
    the sheet's own text says nothing of a polarity or a lamp (ENDS_SAID; no text: no answer), and the part search, never
    the read, describes one of two kinds of part, whole:
      a tactile switch with one contact (ONE_SWITCH; KiCad's SW_Push is used on such a land for the same reason);
      a piezo sounder (PIEZO_SOUNDER) that the PDF calls a transducer, externally driven, and nothing 'driven' otherwise:
      a bare piezo disc takes an alternating voltage. One with its own drive circuit has a + and a -.
    Which pad is 1 changes nothing on the board, so no read, and no two reads, can have it the wrong way round."""
    ext = (res.get("sidecar") or {}).get("extraction")
    said = " ".join(str((job or {}).get("search_description") or "").upper().split())
    if not isinstance(ext, dict) or not bare_two(res) or {str(p) for p in pads or ()} != {"1", "2"} or not (job or {}).get("data") or \
            D.not_two_terminals(res.get("spec"), dict(ext, pins=[])) or D.polarity_marks(res.get("spec"), ext):
        return None
    if not ONE_SWITCH.fullmatch(said) and not PIEZO_SOUNDER.fullmatch(said):
        return None
    from . import pin_text as PT
    text = " ".join(" ".join(str(t or "") for t in PT.page_texts(job["data"]).values()).lower().split())
    if not text or ENDS_SAID.search(text):
        return None
    if ONE_SWITCH.fullmatch(said):
        return f"one contact between pads 1 and 2, either way round (the part search: '{said.lower()}')"
    if set(re.findall(r"\b(\w+)[ -]driv(?:en|e|ing)\b", text)) == {"externally"} and "transducer" in text:
        return "a piezo transducer driven from outside has no polarity: pads 1 and 2 either way round"
    return None


def two_pad_symbol(job, res, text):
    """(symbol key, why) when the footprint `text` (.kicad_mod) built from a datasheet read may take the generic
    two-pin symbol of a part with no polarity, or None (the part is then held for its pin list, as before).
    Every one of these, or nothing:
      the BOM's designator and the part search both call the part a fuse (job["two_pad"]: two_pad_said), never the read;
      the read lists no pins, counts no more than two, joins no pads (same_net) and marks no polarity or pin 1 anywhere
      (datasheet.polarity_marks);
      the land's copper is exactly two SMD pads, numbered 1 and 2, apart from each other (a third pad, a mounting pad,
      two pads of one number, a clip's or a holder's through-hole legs, copper that touches: none).
    The symbol decides nothing about release: the land still needs its independent confirmation (read_confirmed)."""
    key = (job or {}).get("two_pad")
    if key not in TWO_PAD_SYMBOLS or not isinstance(key, str) or not isinstance(text, str):
        return None
    spec, side = res.get("spec") or {}, res.get("sidecar") or {}
    ext = side.get("extraction")                      # the read as given: what process() set aside still counts here
    if not isinstance(ext, dict) or (res.get("symbol") or {}).get("pins") or side.get("pins") \
            or spec.get("package_type") not in ("chip", "molded", "custom"):
        return None
    if D.not_two_terminals(spec, ext) or D.polarity_marks(spec, ext):
        return None
    try:
        every = []
        for p in sexpr.find(sexpr.parse(text), "pad"):
            at, size, layers = sexpr.first(p, "at"), sexpr.first(p, "size"), (sexpr.first(p, "layers") or ["layers"])[1:]
            turn = float(at[3]) % 180 if len(at) > 3 else 0.0
            if turn not in (0.0, 90.0):               # a pad turned by another angle: its copper is not its size's box
                return None
            w, h = (float(size[2]), float(size[1])) if turn else (float(size[1]), float(size[2]))
            every.append({"number": str(p[1]).strip('"'), "type": str(p[2]), "shape": str(p[3]), "x": float(at[1]),
                          "y": float(at[2]), "w": w, "h": h,
                          "copper": any(str(l).strip('"').endswith(".Cu") for l in layers)})
    except Exception:                                 # noqa: BLE001 -- a land that does not parse takes no symbol
        return None
    every = [q for q in every if q["type"] != "np_thru_hole"]   # (a bare hole, a locating peg's: no copper)
    pads = [q for q in every if q["copper"]]
    if any(q["number"] for q in every if not q["copper"]):   # (a wide pad's paste windows: no copper and no number)
        return None
    if len(pads) != 2 or sorted(q["number"] for q in pads) != ["1", "2"] or \
            any(q["type"] != "smd" or q["shape"] not in ("rect", "roundrect", "oval", "circle") for q in pads):
        return None
    a, b = pads
    if not (abs(a["x"] - b["x"]) - (a["w"] + b["w"]) / 2 > 1e-6 or abs(a["y"] - b["y"]) - (a["h"] + b["h"]) / 2 > 1e-6):
        return None                                   # copper that touches or overlaps: one terminal, not two
    what = "resettable fuse" if key == "Polyfuse" else "fuse"
    return key, (f"the datasheet numbers no pins, as a {what} has none to name: the BOM's designator and the part search "
                 f"both call the part a {what}, and the land is two separate pads, 1 and 2, right either way round")


LAND_POS_TOL, LAND_SIZE_TOL = 0.15, 0.15        # mm: a maker's land drawn by KiCad and read from the datasheet


# mm, mm, ratio: a maker's land for a package against the standard land for it. A maker moves a pad along its lead (in
# or out, by up to NEAR_POS) and resizes it, never along the row: the pitch is the package's (NEAR_PITCH), so the land
# of the next package down the family (SC-70 for SOT-23: 0.3 mm less pitch) is not near
NEAR_POS, NEAR_PITCH, NEAR_SIZE = 0.3, 0.05, (0.4, 2.5)
NEAR_SQUARE = (0.75, 1.34)      # a pad with no lead direction (an exposed pad, a square pad): its size is the package's


def ordering_says(facts, part):
    """{"pins", "package", "page", "part"} the datasheet's own ordering table gives for exactly this part number
    (ds_route.ordering_facts, read in code; package with its pin count: TSSOP-16), or None. The rows it found agree on
    the pin count; the package word is the first row's, so it is kept only when that row is this very number (a
    tape-and-reel letter apart): the row of LM358 may be the SOIC's, the TSSOP's or the VSSOP's."""
    from . import ds_route as DR
    if not facts or not isinstance(facts.get("pins"), int):
        return None
    exact = DR.mpn_variants(facts.get("part")) & DR.mpn_variants(part)
    word = re.match(r"[A-Z][A-Z0-9]*(?:-\d[A-Z0-9]*)?", str(facts.get("package") or "").upper()) if exact else None
    word = word.group(0) if word else ""              # 'SOT-23- THIN (DDC)' and five pins: SOT-23-5
    return {"pins": facts["pins"], "page": facts.get("page"), "part": str(facts.get("part") or ""),
            "package": f"{facts['pins']}-{word}" if word.endswith("BGA") else f"{word}-{facts['pins']}" if word else ""}


DIP_FIT = 0.35                  # mm a read's pin may sit from the land's pad of its number (a row read 0.3 mm wide)


def _dip_land(kicad_text):
    """A land that is a plain dual-in-line land (every numbered pad a plated hole, two rows 300 / 400 / 600 / 900 mil
    apart, 2.54 mm pitch, numbered down one row and back up the other: datasheet.dip_table) -> ({number: (x, y)},
    its smallest hole), else None."""
    from . import footprint_bench as FB
    pads = [q for q in FB.numbers(kicad_text)["pads"] if str(q[0]).strip()]
    if len(pads) < 4 or any(not q[5] for q in pads) or len({str(q[0]) for q in pads}) != len(pads):
        return None
    table = {"package_type": "custom", "pad_table": {"unit": "mm", "y_axis": "down", "origin": "center", "pads": [
        {"number": str(q[0]), "x": q[1], "y": q[2], "type": "tht", "shape": "circle", "d": max(q[3], q[4]), "drill": q[5]}
        for q in pads]}}
    if not D.dip_table(table):
        return None
    return {str(q[0]): (q[1], q[2]) for q in pads}, min(q[5] for q in pads)


def dip_read_clash(spec, kicad_text, built):
    """read_land_clash for a plain DIP land (KiCad's Package_DIP, the standard table's DIP rows: picked by the part
    search's case, never drawn from this part's datasheet) against a read whose pad table gives the part's pins:
    'footprint: ...' when the read's pins are not through-hole, are not the land's numbers, do not sit on the land's
    pads of the same numbers (the read turned by quarter turns, never mirrored: another row spacing, a shrink pitch,
    a numbering that runs the other way), or when the hole or the lead the datasheet prints is larger than the land's
    hole. A land that is no DIP, or a read with no pad table, says nothing here."""
    from . import footprint_adv as FA
    if not isinstance(spec, dict) or spec.get("package_type") not in D.DRAWN_TABLE or not spec.get("pad_table"):
        return None
    land = _dip_land(kicad_text)
    if not land:
        return None
    at, hole = land
    say = lambda what: (f"footprint: the land built is {built} but this part's datasheet read gives {what}: "
                        "check which package the part has")
    laid = D._tht_layout(spec) or (D._tht_layout(D._unsized_dip(spec)) if D._unsized_dip(spec) else None)
    if not laid:
        try:
            kinds = {q["kind"] for q in FA.table_layout(spec)[0] if q["role"] == "pin"}
        except Exception:                             # a table that cannot be laid out says nothing
            return None
        return say("pads that are not through-hole (the land is a through-hole DIP)") if kinds == {"smd"} else None
    pins = {str(q["num"]): (q["x"], q["y"]) for q in laid[0]}
    if set(pins) != set(at) or len(pins) != len(laid[0]):
        return say(f"{len(laid[0])} pins numbered {', '.join(sorted(pins, key=lambda v: (len(v), v))[:6])}"
                   f"{' ...' if len(pins) > 6 else ''} (the land has {len(at)})")
    near = min(((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 for a, (ax, ay) in pins.items() for b, (bx, by) in pins.items() if a != b)
    if abs(near - 2.54) > 0.15:
        return say(f"pins {near:.3g} mm apart (the land's pitch is 2.54 mm)")
    mid = lambda pts: (sum(x for x, _ in pts.values()) / len(pts), sum(y for _, y in pts.values()) / len(pts))
    (cx, cy), (lx, ly) = mid(pins), mid(at)
    off = min(max(((u - (at[n][0] - lx)) ** 2 + (v - (at[n][1] - ly)) ** 2) ** 0.5
                  for n, (u, v) in ((n, turn(x - cx, y - cy)) for n, (x, y) in pins.items()))
              for turn in (lambda x, y: (x, y), lambda x, y: (-y, x), lambda x, y: (-x, -y), lambda x, y: (y, -x)))
    if off > DIP_FIT:
        return say(f"its pins at other places (one is {off:.2f} mm from the land's pad of its number, however the "
                   "part is turned: another row spacing or another pin numbering)")
    drills = [min(q["drill"]) if isinstance(q.get("drill"), (tuple, list)) else q.get("drill") for q in laid[0]]
    drills = [d for d in drills if isinstance(d, (int, float)) and d > 0]
    if drills and not D.holes_unread(spec) and D._tht_layout(spec) and max(drills) > hole + 0.05:
        return say(f"a {max(drills):g} mm hole (the land's is {hole:g} mm)")
    lead = D._lead_max(spec)
    if lead and lead > hole - 0.1:
        return say(f"leads up to {lead:g} mm wide (the land's hole is {hole:g} mm)")
    return None


PITCH_RANGE = 0.2            # a printed pitch range wider than this share of its nominal names no one package


def printed_pitch(res):
    """(min, max) mm of the pitch the read's drawing prints, or None: both limits given round the nominal the read
    used, no wider than PITCH_RANGE of it. Diodes prints SOT-23's lead spacing 1.78 / 1.83 / 2.05."""
    v = (((res.get("sidecar") or {}).get("dimensions") or {}).get("pitch") or {}).get("mm") or {}
    lo, nom, hi = (v.get(k) for k in ("min", "nom", "max"))
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    if not all(num(x) for x in (lo, nom, hi)) or not 0 < lo <= nom <= hi or hi - lo > PITCH_RANGE * nom or \
            (res.get("spec") or {}).get("pitch") != nom:
        return None
    return lo, hi


def read_land_clash(spec, kicad_text, built, pitch_range=None):
    """'footprint: ...' when a datasheet read of this part names a leaded or no-lead package whose pin count, pitch,
    lead span, body or exposed pad the land built from another source (a KiCad or table land picked by the part search's package or the BOM)
    does not have: a part search that names the wrong package of a family (an MSOP-8 listing on a SOIC-8 part, SC-70-5
    on a SOT-23-5 one) builds a land the datasheet itself says is not this part's (built-wrong hunt 2026-12-06). The
    read is not trusted to build; it only stops a land it contradicts. A read with no such numbers, or a land with no
    rows of pads to measure, says nothing. A read that is a pad table is compared only with a plain DIP land
    (dip_read_clash). pitch_range: printed_pitch(res): a three-lead land whose pitch lies inside the drawing's own
    printed limits is not contradicted by its nominal (Diodes' SOT-23, 1.78 to 2.05 with 1.83 typical, on the 1.9 mm
    land: DMG3415U 2026-12-22); an SC-70's 1.3 mm lies in no SOT-23's limits."""
    from . import sexpr as SX
    dip = dip_read_clash(spec, kicad_text, built)     # a through-hole pad table against a plain DIP land
    if dip:
        return dip
    c = CC.critical(spec) if isinstance(spec, dict) else {}
    if c.get("package_type") not in ("gullwing", "qfp", "qfn") or not c.get("pin_count"):
        return None
    try:
        pads = [q for q in SX.pads(SX.parse(kicad_text)) if str(q["number"]).strip()]
    except Exception:                                 # noqa: BLE001 -- the caller's note: the check could not run
        raise ValueError("the land built does not parse")
    # the leads only (review 2026-12-06): a number several pads share is an exposed pad, a tab or its thermal vias /
    # paste split, and a pad much bigger than the usual lead pad is an exposed pad or a tab
    count = {}
    for q in pads:
        count[str(q["number"])] = count.get(str(q["number"]), 0) + 1
    areas = sorted(q["w"] * q["h"] for q in pads) or [0]
    usual = areas[len(areas) // 2]
    leads = [q for q in pads if count[str(q["number"])] == 1 and q["w"] * q["h"] <= 3 * usual
             and not (c.get("has_ep") and abs(q["x"]) < 0.3 and abs(q["y"]) < 0.3)]
    nums = {str(q["number"]) for q in leads}
    if len(leads) < 3:
        return None
    say = lambda what: (f"footprint: the land built is {built} but this part's datasheet read gives {what}: "
                        "check which package the part has")
    n = c["pin_count"]
    tab = isinstance(spec.get("tab"), dict) and spec["tab"]
    # a read's pin count may count its exposed pad or tab as a pin, and a tab land may be built as a lead: one either way
    dropped = len({str(q["number"]) for q in pads} - nums)   # a tab or exposed pad left out of the leads
    slack = 1 if (c.get("has_ep") or tab or dropped) else 0
    if abs(len(nums) - n) > slack:
        return say(f"{n} pins (the land has {len(nums)})")
    gaps = []
    for axis, other in (("x", "y"), ("y", "x")):      # pads in one row share x (or y): their spacing is the pitch
        rows = {}
        for q in leads:
            rows.setdefault(round(q[axis], 2), []).append(q[other])
        for row in rows.values():
            row = sorted(row)
            gaps += [round(b - a, 3) for a, b in zip(row, row[1:]) if b - a > 0.05]
    pitch = c.get("pitch")
    if gaps and pitch:
        have = min(gaps)
        # a three-lead package (SOT-23, SC-70) has two leads on one side, two pitches apart: either reading of its
        # pitch ('e' 0.95 or 'e1' 1.9) fits a SOT-23 land, and neither an SC-70's 1.3 mm
        fits = [pitch[0]] + ([2 * pitch[0], pitch[0] / 2] if len(nums) == 3 else [])
        within = pitch_range and len(nums) == 3 and any(pitch_range[0] * k <= have <= pitch_range[1] * k
                                                        for k in (1, 2, 0.5))
        # (two leads add up no error along a row: Diodes' SOT-23 prints 1.83, 0.035 mm a lead from the usual 1.9)
        slack = 0.08 if len(nums) == 3 and have > 1.5 else 0
        if not within and all(abs(have - p) > max(0.03, 0.03 * p, slack) for p in fits):
            return say(f"a {pitch[0]:g} mm pitch (the land's is {have:g} mm)")
    span, foot = c.get("lead_span"), c.get("terminal_length")
    if c["package_type"] == "gullwing" and span and foot:
        xs = sorted({round(abs(q["x"]), 2) for q in leads})
        ys = sorted({round(abs(q["y"]), 2) for q in leads})
        both = lambda k: {q[k] > 0 for q in leads} == {True, False}   # rows on both sides: a span to measure
        rows = (2 * xs[-1]) if len(xs) == 1 and both("x") else (2 * ys[-1]) if len(ys) == 1 and both("y") else None
        want = span[0] - foot[0]
        if rows is not None and abs(rows - want) > 0.8:
            return say(f"a {span[0]:g} mm lead span (the land's rows are {rows:g} mm apart, about "
                       f"{want:g} mm expected)")
    # review 2026-12-06 (R2): a no-lead or QFP land of the same pin count and pitch for another body (a 3x3 mm
    # listing on a 2x2 mm DFN-8), and a gull-wing read that left its lead span or foot blank, were not compared.
    # The land's extent across its facing rows of leads (outer pad edge to outer pad edge) stands a known way past
    # the body, or the lead span, it is for; the windows hold every land of the standard table against its own entry
    # with 0.4 mm or more to spare each way (tests/test_review1206_release.py)
    ext = _lead_extent(leads)
    body = [v[0] for v in (c.get("body_length"), c.get("body_width")) if v]
    kind = c["package_type"]
    if ext and kind in ("qfp", "gullwing") and span and not (kind == "gullwing" and foot):
        spans = [span[0]] + [v[0] for v in [CC._val(spec.get("lead_span_y"))] if v]
        lo, hi = (0.2, 1.8) if kind == "qfp" else (-0.2, 2.25)
        if not _extent_fits(ext, spans, lo, hi):
            return say(f"a {'/'.join(f'{v:g}' for v in dict.fromkeys(spans))} mm lead span (the land's leads reach "
                       f"{'/'.join(f'{v:g}' for v in ext)} mm, outer edge to outer edge)")
    elif ext and body and len(ext) + len(body) > 2 and not (kind == "gullwing" and span and foot):
        # (two rows and one body number: it may be the side along the rows, which the land's extent does not show)
        lo, hi = {"qfn": (-0.2, 1.2), "qfp": (2.0, 5.6), "gullwing": (0.55, 5.8)}[kind]
        along = (max(len(nums), n) // 2 - 1) * (min(gaps) if gaps else 0) if len(ext) == 1 else 0
        if len(ext) == 1 and len(body) == 2:          # two rows: the body's other side holds the leads along a row
            body = [b for b, o in zip(body, body[::-1]) if o >= along - 0.3] or body
        if not _extent_fits(ext, body, lo, hi):
            return say(f"a {'x'.join(f'{v:g}' for v in body)} mm body (the land's leads reach "
                       f"{'/'.join(f'{v:g}' for v in ext)} mm, outer edge to outer edge)")
    ep = sorted(v[0] for v in (c.get("ep_length"), c.get("ep_width")) if v)
    centre = [q for q in pads if q not in leads and abs(q["x"]) < 0.3 and abs(q["y"]) < 0.3]
    if len(ep) == 2 and centre and kind in ("qfn", "qfp"):      # both have an exposed pad: one of another size class
        q = max(centre, key=lambda q: q["w"] * q["h"])
        have = sorted((q["w"], q["h"]))
        if any(abs(a - b) > 1.0 and abs(a - b) > 0.4 * max(a, b) for a, b in zip(ep, have)):
            return say(f"a {ep[0]:g}x{ep[1]:g} mm exposed pad (the land's is {have[0]:g}x{have[1]:g} mm)")
    return None


def _lead_extent(leads):
    """The distance from outer pad edge to outer pad edge across each pair of facing rows of a land's lead pads ->
    [x extent, y extent] (one number for a two-row land), [] when no leads face each other. A lead pad's long side
    points out of the body, so it says which side the pad is on."""
    out = []
    for a, s, o in (("x", "w", "h"), ("y", "h", "w")):
        side = [q for q in leads if q[s] > 1.05 * q[o]]
        if len(side) >= 2 and {q[a] > 0 for q in side} == {True, False}:
            out.append(round(max(q[a] + q[s] / 2 for q in side) - min(q[a] - q[s] / 2 for q in side), 3))
    return out


def _extent_fits(ext, sizes, lo, hi):
    """Each extent of a land stands lo .. hi past a size of the package (its body, or its lead span), each size used
    once: which is the length and which the width is not a land's or a read's to say."""
    sizes = list(sizes)
    fit = lambda e, b: lo <= e - b <= hi
    if len(ext) == 1 or len(sizes) == 1:
        return any(fit(e, b) for e in ext for b in sizes)
    return any(fit(ext[0], a) and fit(ext[1], b) for a, b in (sizes[:2], sizes[1::-1]))


def near_standard(mine, theirs):
    """The maker's land `mine` is a land for the package the standard land `theirs` is for: the same pad numbers, and
    each pad's centre within NEAR_POS of the standard pad of that number along one axis and NEAR_PITCH along the other
    (both centred on their pads, not turned: one builder's frame), neither side of it under NEAR_SIZE[0] or over NEAR_SIZE[1] times the standard pad's. A land read
    from another package's drawing of a family datasheet (a second read of the same pages may pick it too) fails here:
    the standard land comes from the part search's package, not from the PDF. -> (True, how) or (False, why)."""
    from . import footprint_bench as B
    try:
        pa, pb = B.numbers(mine)["pads"], B.numbers(theirs)["pads"]
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    if not pa or sorted(str(p[0]) for p in pa) != sorted(str(p[0]) for p in pb) or len({str(p[0]) for p in pa}) != len(pa):
        return False, "other pad numbers"

    def centred(ps):
        cx = (min(p[1] for p in ps) + max(p[1] for p in ps)) / 2
        cy = (min(p[2] for p in ps) + max(p[2] for p in ps)) / 2
        return {str(p[0]): (p[1] - cx, p[2] - cy, p[3], p[4]) for p in ps}
    A, Bc = centred(pa), centred(pb)
    worst = 0.0
    areas = sorted(q[2] * q[3] for q in Bc.values())
    big = 4 * areas[len(areas) // 2] if len(areas) > 2 else float("inf")     # an exposed pad among leads
    two = None
    if len(Bc) == 2:            # two pads: the lead runs from one pad to the other, whatever the pad's shape
        (x1, y1, _, _), (x2, y2, _, _) = Bc.values()
        two = "x" if abs(x1 - x2) >= abs(y1 - y2) else "y"
    for n, (x, y, w, h) in A.items():
        qx, qy, qw, qh = Bc[n]
        d = max(abs(qx - x), abs(qy - y))
        # along the lead: the standard pad's long side (a square pad: either axis)
        square = not (qw >= 1.2 * qh or qh >= 1.2 * qw)
        across = abs(qy - y) if two == "x" else abs(qx - x) if two == "y" else \
            abs(qy - y) if qw >= 1.2 * qh else abs(qx - x) if qh >= 1.2 * qw else max(abs(qx - x), abs(qy - y))
        # a maker makes a pad longer or shorter along its lead; across it the pad is the lead's (a chip's: the body's)
        # width, and a pad far larger than the rest (an exposed pad) or square has no lead direction at all
        tight = NEAR_SQUARE
        wide_x = two == "x" if two else qw >= 1.2 * qh
        rw, rh = ((NEAR_SIZE, tight) if wide_x else (tight, NEAR_SIZE)) if (two or not square) and qw * qh < big else (tight, tight)
        if d > NEAR_POS or across > NEAR_PITCH or not all(lo <= a / b <= hi for a, b, (lo, hi) in ((w, qw, rw), (h, qh, rh)) if b > 0):
            return False, f"pad {n} is {d:.2f} mm from the standard pad, {w:g} x {h:g} against {qw:g} x {qh:g}"
        worst = max(worst, d)
    return True, f"{len(A)} pads within {worst:.2f} mm of the standard land's"


FOOT_TOL, FOOT_WIDTH_TOL = 0.05, 0.02     # mm: eval.score's TOL["pos"]; a pad's width against the lead's nominal


def covers_foot(mine, entry, theirs=None):
    """Decision of 2026-12-01 (review 2026-11-25, R3; Oliver: "yes"): the maker's land `mine` (.kicad_mod text) is kept
    only when each lead's pad covers that lead's foot by the package table's own numbers (`entry`, a stdparts.packages()
    entry), never by the read's: its outer end reaches the nominal lead tip (lead_span / 2; the body's end for a chip,
    QFN or DFN), its inner end reaches the nominal heel (the tip less terminal_length nom), and it is at least as wide as
    the lead (terminal_width nom; a chip's pad may be narrower than its body). A pad far larger than the rest (an
    exposed pad) has no lead. The pads are matched by number on the standard land `theirs` built from the same entry
    (built from the entry when not given), each in its own frame about the footprint's origin. A pad the standard land puts
    on no lead (a small exposed pad) is not checked, and where KiCad's checked land itself stops short of the nominal
    foot the maker's pad need reach only as far as it does. Missing numbers (a hand-drawn KiCad land with no lead
    table): False. -> (True, how) or (False, why)."""
    from . import footprint_bench as B, footprint_gen as FG, stdparts as SP
    t = entry.get("package_type")
    try:
        T = FG.dim(entry.get("terminal_length"))
        inner = FG.dim(entry.get("inner_span")) if not T else None
        W = FG.dim(entry.get("terminal_width")) if t != "chip" else None
        if t in ("gullwing", "qfp"):
            sx = FG.dim(entry.get("lead_span"))
            sy = FG.dim(entry.get("lead_span_y") or entry.get("lead_span"))
        elif t in ("qfn", "chip"):
            sx, sy = FG.dim(entry.get("body_length")), FG.dim(entry.get("body_width"))
        else:
            sx = sy = None
    except (KeyError, TypeError, ValueError):
        sx = sy = T = inner = None
    if not (T or inner) or not (sx or sy) or (t not in ("chip",) and not W):
        return False, f"the package table gives no lead foot for a {t or 'package of this kind'} to check its pads against"
    try:
        pa = B.numbers(mine)["pads"]
        pb = B.numbers(theirs if theirs is not None else SP.build(entry["name"])[0])["pads"]
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"

    # in each footprint's own frame (its origin is where the part is placed), never re-centred on the pads: a land
    # off-centre about its origin leaves the far leads short of their pads (code review 2026-12-01)
    if not pa or not pb:
        return False, "no pads"
    A, Bc = ({str(p[0]): (p[1], p[2], p[3], p[4]) for p in ps} for ps in (pa, pb))
    areas = sorted(q[2] * q[3] for q in Bc.values())
    big = 4 * areas[len(areas) // 2] if len(areas) > 2 else float("inf")
    two = None
    if len(Bc) == 2:
        (x1, y1, _, _), (x2, y2, _, _) = Bc.values()
        two = "x" if abs(x1 - x2) >= abs(y1 - y2) else "y"
    n = 0
    for num, (x, y, w, h) in sorted(A.items()):
        if num not in Bc:
            return False, f"pad {num} is not the standard land's"
        qx, qy, qw, qh = Bc[num]
        if qw * qh >= big:
            continue                                  # an exposed pad: no lead to cover
        on_x = two == "x" if two else qw >= 1.2 * qh if (qw >= 1.2 * qh or qh >= 1.2 * qw) else abs(qx) >= abs(qy)
        c, l, across, span = (abs(x), w, h, sx) if on_x else (abs(y), h, w, sy)
        qc, ql = (abs(qx), qw) if on_x else (abs(qy), qh)
        if not span:
            return False, f"the package table gives no lead span for pad {num}'s side"
        toe = span[1] / 2
        heel = toe - T[1] if T else inner[1] / 2
        if qc + ql / 2 < heel:
            continue                                  # the standard land puts no lead there (a small exposed pad)
        # where KiCad's checked land itself stops short of the nominal foot (a QFN's inner ends kept clear of a large
        # exposed pad), the maker's pad need reach only as far as the standard pad does
        toe, heel = min(toe, qc + ql / 2), max(heel, qc - ql / 2)
        why = []
        if c + l / 2 < toe - FOOT_TOL:
            why.append(f"its outer end at {c + l / 2:.2f} mm is short of the lead tip at {toe:.2f}")
        if c - l / 2 > heel + FOOT_TOL:
            why.append(f"its inner end at {c - l / 2:.2f} mm is past the lead's heel at {heel:.2f}")
        if W and across < W[1] - FOOT_WIDTH_TOL:
            why.append(f"it is {across:g} mm wide, narrower than the lead ({W[1]:g})")
        if why:
            return False, f"pad {num} does not cover its lead's foot by the package table: " + "; ".join(why)
        n += 1
    if not n:
        return False, "no lead pad to check"
    return True, f"{n} pads cover their leads' feet by the package table's numbers"


NO_CENTRE_PAD = re.compile(r"(.+)_([A-Z][A-Za-z0-9-]*x[A-Za-z0-9-]*)_NoCentralPad")
PAD_PIN = re.compile(r"(?i)(?:^|[^A-Z0-9])(?:E?PAD|EP|DAP|TAB|THERMAL|SLUG|PADDLE)(?:[^A-Z0-9]|$)|EXPOSED|DIE[ _-]?PAD")


def no_centre_pad_land(mpn, case, device, land, pins, names):
    """A part search's case that says 'Exposed Pad' where KiCad's land for the part's own series is drawn with no
    centre pad (Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad: the maker says to put no copper under the die
    pad). The same package only when all of these hold: the land's name ends '_<series>_NoCentralPad', <series> being
    the MPN's own (KiCad's x one character, the rest at least 4 characters, the MPN going on with no further letter or
    digit: SHT4x for SHT40-AD1B-R2, never for SHT401); without those words the land's name and the case without
    'Exposed Pad' are one package (case_fits_land: family, pad count, body, no other pitch); and the symbol (pins:
    [(number, name)]) has exactly the land's numbered pins 1..N, none of them a pad (EP, PAD, an exposed / thermal pad).
    Whether the datasheet's pin table lists a pad pin is the caller's pin-table check. -> True / False."""
    m = NO_CENTRE_PAD.fullmatch(str(land or "").split(":")[-1])
    if not m or not re.search(r"(?i)\bExposed Pad\s*$", str(case or "")):
        return False
    series = m.group(2).upper()
    fixed = [c for c in series if c != "X"]
    raw = str(mpn or "").upper()
    if series.count("X") != 1 or len(fixed) < 4 or len(raw) < len(series) or \
            any(a != "X" and a != b for a, b in zip(series, raw)) or raw[len(series):len(series) + 1].isalnum():
        return False
    plain = re.sub(r"(?i),?\s*Exposed Pad\s*$", "", str(case)).strip()
    if not case_fits_land(plain, device, m.group(1), names):
        return False
    n = int(CASE_SHAPE.fullmatch(plain).group(1))
    nums = [str(p[0]) for p in pins or ()]
    if sorted(nums, key=lambda s: (len(s), s)) != [str(i) for i in range(1, n + 1)]:
        return False
    return not any(PAD_PIN.search(str(p[1] or "")) for p in pins)


PAD_CELL = re.compile(r"E-?PAD|EP|PAD|DAP|TAB|SLUG|PADDLE|THERMAL|EXPOSED")   # a pad's cell, in capitals as tables print it
PAD_WORD = re.compile(r"(?i)E-?PAD|EP|EXP|PAD|TAB|POWERPAD|DAP|SLUG|PADDLE|HEATSINK")   # a pad's cell in any case
PAD_KIND = re.compile(r"(?i)EXPOSED|THERMAL|DIE|CENTRE|CENTER|BOTTOM|BACKSIDE|BACK|HEAT")   # '<kind> pad' / 'heat sink'
PAD_TAIL = re.compile(r"(?i)PAD|SLUG|SINK")
ROW_LEAD = re.compile(r"[0-9]+|[-\u2013\u2014]")              # a row's pin number, or a dash for none
ROW_NAME = re.compile(r"[A-Z0-9][A-Z0-9_/+\-]*")                # a pin-name cell: GND, VSS, NC, EP


def pad_row_printed(text):
    """A page of a pin table prints a row for an exposed / thermal pad: a line that starts with a pad's cell (EP, EPAD,
    PAD, DAP, TAB, THERMAL ... in capitals) and goes on ('EP PAD Thermal pad ...'), or a table row whose name is one
    ('5 EP Exposed pad', '5 Exposed pad ...'). In any case too (second review 2026-12-09): a line that begins with at
    most a pin number or a dash and at most one pin-name cell (GND, VSS, EP), then a pad word (EP, EPAD, E-PAD, EXP,
    PAD, TAB, PowerPAD, DAP, slug, paddle, heatsink, or exposed / thermal / die / centre / center / bottom / backside
    pad, heat sink / slug), and either had the number / name cell before it or goes on as a table's next cell does
    (after a colon, or with a capital, a digit, a sign or another pad word: 'Exposed Pad - Connect to VSS', 'ePad VSS',
    'E-Pad: connect to VSS', '5 GND Exposed pad'). Prose about the pad ('The die pad is not directly connected',
    'Soldering of the die pad', a heading's 'pad soldered') and a figure's label alone on its line ('die pad') are
    none."""
    from . import pin_text as PT
    for line in str(text or "").splitlines():
        cells = line.split()
        if len(cells) >= 2 and PAD_CELL.fullmatch(cells[0].strip(",:;")):
            return True
        bare = [re.sub(r"\(\w*$", "", c.strip(",:;()[]")) for c in cells]      # ('EP(5)': the pad's cell 'EP')
        at = 1 if bare[:1] and ROW_LEAD.fullmatch(bare[0]) else 0          # a pin number or a dash
        for named in (False, True):                                         # the pad word, or a name cell before it
            if named and not (at < len(bare) and ROW_NAME.fullmatch(bare[at])):
                break
            i = at + named
            size = 1 if i < len(bare) and PAD_WORD.fullmatch(bare[i]) else \
                2 if i + 1 < len(bare) and PAD_KIND.fullmatch(bare[i]) and PAD_TAIL.fullmatch(bare[i + 1]) else 0
            if not size:
                continue
            nxt = bare[i + size:i + size + 2]
            if i > 0 or nxt and (cells[i + size - 1].endswith(":") or not nxt[0][:1].islower() or
                                 PAD_WORD.fullmatch(nxt[0]) or
                                 len(nxt) == 2 and PAD_KIND.fullmatch(nxt[0]) and PAD_TAIL.fullmatch(nxt[1])):
                return True
    for cells, cols in PT._rows(str(text or "")):
        if cols[0][0] == 0 and cols[-1][0] + 1 < len(cells):
            after = cells[cols[-1][0] + 1:]
        elif cols[0][0] == 1:
            after = cells[:1]
        else:
            continue
        if PAD_CELL.fullmatch(after[0].strip(",:;")) or \
                re.match(r"(?i)(?:exposed|thermal|die)[ _-]?pad\b", " ".join(after[:2])):
            return True
    return False


def no_centre_pad_table(v, data):
    """The pin-table verdict v (pin_text.check_pdf on data, the part's PDF) for a part on KiCad's land of its series
    drawn with no centre pad (no_centre_pad_land): 'agreed' stands only when the agreeing table's page(s) print no pad
    row (pad_row_printed; review 2026-12-09, LOW 5); with no agreeing table no pinout drawing may confirm it (doubt:
    whether the drawing has a pad is not checked) -> the verdict to go on with."""
    from . import pin_text as PT, pin_sources as PS
    if v.get("status") != "agreed":
        return dict(v, doubt=True)
    try:
        texts = PT.page_texts(data)
        pages = sorted(set(PS._pages(v)))            # every page of the table, and the next one: a pad row carried over to it
        pages.append(pages[-1] + 1)
        hit = next((pg for pg in pages if pad_row_printed(texts.get(pg))), None)
    except Exception as e:                            # a check that breaks confirms nothing
        return {"status": "unchecked", "doubt": True, "why": f"the pad row check could not run ({type(e).__name__})"}
    if hit is None:
        return v
    return {"status": "unchecked", "doubt": True, "page": hit,
            "why": f"page {hit}'s pin table prints a pad row, and KiCad's land for the series has no centre pad"}


def chain_pins(chain, sym_ref):
    """A KiCad symbol's [(number, name)] from its extends chain, [] when it cannot be read."""
    try:
        sym = K.convert_symbol(chain, str(sym_ref).split(":")[-1], None, (), None, [])
        return [(pr[1].get("num"), pr[1].get("name")) for pr in sym["prims"] if pr[0] == "pin"]
    except Exception:
        return []


def searched_land(case, device):
    """KiCad's land that the part search's device package names exactly ('SOT-563', 'TSOT-23-8': DigiKey's 'Supplier
    Device Package'), when its case text lists that name too (or gives none) and the name is not one stdparts calls
    ambiguous (KiCad's SOT-23-3 is another body than a distributor's) -> 'Lib:Name' or None. For checking a datasheet
    read's land only (Run.series_land_agrees), never for choosing one: these lands are outside the checked standard
    table. 2026-12-01."""
    from . import stdparts as SP
    dev = str(device or "").strip()
    lib = SP.kicad_names().get(dev) if dev else None
    if not lib or SP._norm(dev) in SP.AMBIGUOUS or LAND_VARIANT_NAME.search(dev):
        return None
    listed = {SP._norm(w) for w in re.split(r"\s*,\s*", str(case or "")) if w.strip()}
    if listed and SP._norm(dev) not in listed:
        return None
    return f"{lib}:{dev}"


CRYSTAL_SHEET = re.compile(r"(?i)\b(?:crystal\s+units?|quartz\s+crystals?|(?:SMD|SMT|ceramic\s+package)\s+crystals?)\b")
CRYSTAL_CODE = re.compile(r"(?<![0-9])(1210|1612|2016|2520|3225|5032|6035|7050)(?![0-9])")


def crystal_size_land(mpn, pins):
    """KiCad's plain four-pad crystal land of the metric size code the part number itself prints right after its maker's
    letters (NX2016SA -> Crystal_SMD_2016-4Pin_2.0x1.6mm) -> 'Lib:Name' or None. The size comes from the number that is
    ordered, not from the read. Only to CHECK a read's land (Run.series_land_agrees), pad for pad and number for
    number; one land of that code, or none."""
    from . import stdparts as SP
    m = re.match(r"[A-Za-z]{1,6}-?" + CRYSTAL_CODE.pattern, str(mpn or "").strip())
    if not m or pins != 4 or len(CRYSTAL_CODE.findall(str(mpn))) != 1:
        return None
    got = [(n, lib) for n, lib in SP.kicad_names().items()
           if re.fullmatch(rf"Crystal_SMD_{m.group(1)}-4Pin_[\d.]+x[\d.]+mm", n)]
    return f"{got[0][1]}:{got[0][0]}" if len(got) == 1 else None


def upright_fit(a, b):
    """Every numbered pad of two lands in the same place and of the same size as drawn or turned half round, never a
    quarter: a small crystal's pads stand nearly in a square (1.35 x 1.05 mm), so a read numbered from the next corner,
    its crystal on the ground pads, fits KiCad's land turned 90 degrees within the tolerance (lands_agree)."""
    from . import footprint_bench as B
    try:
        pa, pb = ({str(p[0]): p for p in B.numbers(t)["pads"]} for t in (a, b))
    except Exception:                                 # noqa: BLE001 -- not readable: no fit
        return False
    if not pa or set(pa) != set(pb):
        return False
    mid = lambda ps, k: (min(p[k] for p in ps.values()) + max(p[k] for p in ps.values())) / 2
    ca, cb = [(mid(ps, 1), mid(ps, 2)) for ps in (pa, pb)]
    return any(all(max(abs(turn * (p[1] - ca[0]) - (pb[n][1] - cb[0])), abs(turn * (p[2] - ca[1]) - (pb[n][2] - cb[1])))
                   <= LAND_POS_TOL and max(abs(p[3] - pb[n][3]), abs(p[4] - pb[n][4])) <= LAND_SIZE_TOL
                   for n, p in pa.items()) for turn in (1, -1))


def grouped_lands_agree(read, kicad, groups, tol=None, turns=None):
    """A KiCad land that numbers several pads alike (a tact switch's 1, 1, 2, 2: the pads one contact joins) against a
    read's land numbered pad by pad (1 to 4) -> (True, how) or (False, why). The same land when the copper is the same
    with the repeated numbers left aside: every pad (holes too) at the other's place and of its size within
    LAND_POS_TOL / LAND_SIZE_TOL, centred, turned 0 / 90 / 180 / 270 degrees, one pad for one; a pad KiCad numbers
    once keeps its number (a connector's contacts beside its MP, MP or SH x4: a read counted from the other end or
    mirrored is another land, review 2026-12-09); and under EVERY turn that fits so the read pads that fall on one
    KiCad number are exactly one of the read's own groups (groups: its same_net, the pads it says are joined), each
    read pad in no group standing alone. Each pad's hole is compared as lands_agree(holes=True) does (on both or on
    neither, within LAND_DRILL_TOL). A KiCad land with no number twice, an ambiguous fit (two pads in one place) or a
    turn that pairs other pads: no agreement. tol: a closer limit on the pads, asked last (the turns that fit are
    looked for within the wide one, as every one of them counts). turns: a list that gets the quarter turns that fit."""
    try:
        pa, pb = land_holes(read), land_holes(kicad)
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    nums_b = [str(p[0]) for p in pb if p[0]]
    if not pa or len(pa) != len(pb) or len(set(nums_b)) == len(nums_b):
        return False, "not a land with repeated pad numbers of the same pad count"
    nums_a = [str(p[0]) for p in pa if p[0]]
    if len(set(nums_a)) != len(nums_a):
        return False, "the read's land numbers two pads alike"
    want = {frozenset(map(str, g)) for g in groups or () if len(g) > 1}
    if any(not g <= set(nums_a) for g in want) or sum(len(g) for g in want) != len(set().union(*want) if want else ()):
        return False, "the read's joined pads are not its land's pads, or overlap"
    want |= {frozenset([n]) for n in nums_a if not any(n in g for g in want)}

    def centred(ps):
        cx = (min(p[1] for p in ps) + max(p[1] for p in ps)) / 2
        cy = (min(p[2] for p in ps) + max(p[2] for p in ps)) / 2
        return [(str(p[0]), p[1] - cx, p[2] - cy, p[3], p[4], p[6], p[7]) for p in ps]
    once = {n for n in nums_b if nums_b.count(n) == 1}
    A, Bc = centred(pa), centred(pb)
    fits, renumbered, worst, other_hole = [], [], 0.0, None
    for turn in range(4):
        rot = []
        for n, x, y, w, h, hw, hh in A:
            for _ in range(turn):
                x, y, w, h, hw, hh = -y, x, h, w, hh, hw
            rot.append((n, x, y, w, h, hw, hh))
        pairs, used, worst_t, other = {}, set(), 0.0, False
        for n, x, y, w, h, hw, hh in rot:
            near = [i for i, q in enumerate(Bc) if max(abs(q[1] - x), abs(q[2] - y)) <= LAND_POS_TOL
                    and max(abs(q[3] - w), abs(q[4] - h)) <= LAND_SIZE_TOL and bool(q[0]) == bool(n)]
            if len(near) != 1 or near[0] in used:
                break
            used.add(near[0])
            q = Bc[near[0]]
            if not same_hole(q[5:7], (hw, hh)):
                other_hole = other_hole or f"pad {n or '(hole)'}'s hole is not KiCad's ({_hole_text(hw, hh)} " \
                                           f"against {_hole_text(*q[5:7])})"
                break
            worst_t = max(worst_t, abs(q[1] - x), abs(q[2] - y), abs(q[3] - w), abs(q[4] - h))
            other = other or (q[0] in once and q[0] != n)          # a contact KiCad numbers once, numbered otherwise
            if n:
                pairs.setdefault(q[0], set()).add(n)
        else:
            if other:
                renumbered.append(turn)
                continue
            fits.append((turn, {frozenset(g) for g in pairs.values()}))
            worst = max(worst, worst_t)
    if not fits and renumbered:
        return False, (f"other pad numbers: a pad KiCad numbers once has another number in the read (turned "
                       f"{renumbered[0] * 90} degrees)")
    if not fits:
        return False, other_hole or "pads differ by more than 0.15 mm"
    bad = [t for t, got in fits if got != want]
    if bad:
        return False, (f"KiCad's pad numbers join other pads than the read's joined pads (turned {bad[0] * 90} "
                       "degrees)")
    if tol and worst > tol:
        return False, f"pads differ by {worst:.2f} mm"
    if turns is not None:
        turns += [t for t, _ in fits]
    joined = "; ".join(",".join(sorted(g, key=lambda n: (len(n), n))) for g in sorted(want, key=lambda g: sorted(g))
                       if len(g) > 1)
    return True, (f"{len(A)} pads within {worst:.2f} mm, " + (f"{len(once)} of them by their own numbers, the others' "
                  if once else "") + f"numbers aside; KiCad's pad numbers join the read's joined pads {joined}")


def read_joins(res):
    """The pads a datasheet read says are joined inside the part: its same_net groups, those the pin table kept and
    those datasheet.py set aside because the pins carry no shared name (its review line 'same_net: the read lists
    pads 1,2; 3,4 as one net, but the pin table does not give them one name: ...') -> [[pad, ...]]."""
    out = [[str(n) for n in g] for g in ((res.get("spec") or {}).get("same_net") or []) if len(g) > 1]
    for r in res.get("needs_review") or ():
        m = re.match(r"same_net: the read lists pads (.+?) as one net, but the pin table does not give them one name",
                     str(r))
        if m:
            out += [[n.strip() for n in g.split(",")] for g in m.group(1).split("; ")]
    return out or noted_joins(res)


NOTED_JOIN = re.compile(r"(?<![\w.])(\d{1,2})\s*(?:-|\u2013|/|&|and)\s*(\d{1,2})\s+(?:are\s+)?(?:internally\s+|permanently\s+)?"
                        r"(?:connected|joined)(?:\s+(?:together|internally))?(?!\s*(?:when|while|if|on\b|by|through|via|to\b))", re.I)


# ... and the same said of a pair as a whole: "pins 1 and 2 are common, pins 3 and 4 are common" (TL3342), "1-2 are one terminal,
# 3-4 the other" (PTS645)
NOTED_PAIRS = (re.compile(r"(?i)\bpins (\d) and (\d) are common, pins (\d) and (\d) are common(?=\s*(?:[.;]|$))"),
               re.compile(r"(?i)(?<![\w.])(\d)\s*(?:-|\u2013|and)\s*(\d) are one (?:terminal|contact),? (?:and )?(\d)\s*(?:-|\u2013|and)\s*(\d) "
                          r"(?:are )?the other(?=\s*(?:[.;]|$))"))


def noted_joins(res):
    """A switch read's joined contacts where only its notes say them ("Schematic: pins 1-2 are connected together,
    pins 3-4 connected together": PTS645) -> [[pad, ...]] or []. Taken only when the notes name exactly two separate
    pairs that are together every pin of the read, all named by number; a pair closed 'when' something happens is a
    contact, not a join. It is only ever compared with KiCad's own numbering of the land (grouped_lands_agree), never
    used to build."""
    pins = [(str(q.get("num")), str(q.get("name") or "").strip()) for q in (res.get("symbol") or {}).get("pins") or ()]
    if len(pins) != 4 or any(nm not in ("", "~", n) for n, nm in pins):
        return []
    text = " ; ".join(str(x) for x in (res.get("sidecar") or {}).get("notes") or ())
    got = {frozenset(m.groups()) for m in NOTED_JOIN.finditer(text)}
    got |= {frozenset(m.groups()[k:k + 2]) for rx in NOTED_PAIRS for m in rx.finditer(text) for k in (0, 2)}
    if len(got) != 2 or any(len(g) != 2 for g in got) or set().union(*got) != {n for n, _ in pins}:
        return []
    return sorted(sorted(g, key=int) for g in got)


def joins_said(res):
    """'pins 1 and 2 are one contact, 3 and 4 the other' for a numbers-only symbol whose read joins its pins in two
    groups, else '': two pins of one contact look like two contacts in a symbol of bare numbers."""
    pins = [(str(q.get("num")), str(q.get("name") or "").strip()) for q in (res.get("symbol") or {}).get("pins") or ()]
    joins = read_joins(res)
    if len(joins) != 2 or any(nm not in ("", "~", n) for n, nm in pins) or \
            sorted(n for g in joins for n in g) != sorted(n for n, _ in pins):
        return ""
    a, b = (" and ".join(g) if len(g) < 3 else ", ".join(g[:-1]) + " and " + g[-1] for g in joins)
    return f"pins {a} are one contact, {b} the other"


def two_contacts(res, cc, pads):
    """A switch's numbers-only symbol whose pin numbers are proved -> the reason, or None. Its pins have no names, so
    the PDF's text cannot confirm them, and a switch is numbered by rows (1 2 over 3 4), which the pinout drawing's
    ring rule refuses. What could be wrong on the board is which pads are one contact, and an independent source
    settles that: KiCad's own switch land for the part's series is the read's land pad for pad AND its pad numbers
    join exactly the pads the read says are joined (grouped_lands_agree, recorded by series_land_check as 'joins').
    Refused unless the joins make exactly two contacts of two pins or more that are together every pin (a changeover
    or a two-pole switch has more, a lamp's pins stand alone), every pin is named by its number only, and the
    symbol's numbers are exactly the land's pads (pads: its numbered pads, 'MP' aside)."""
    pins = [(str(q.get("num")), str(q.get("name") or "").strip()) for q in (res.get("symbol") or {}).get("pins") or ()]
    nums = [n for n, _ in pins]
    if len(nums) < 4 or len(set(nums)) != len(nums) or any(nm not in ("", "~", n) for n, nm in pins) or \
            {str(p) for p in pads or ()} - {"MP"} != set(nums):
        return None
    for c in (cc or {}).get("checks") or ():
        joins = c.get("joins") if c.get("status") == "agreed" and c.get("source") == "kicad land" else None
        if not joins or not re.match(r"KiCad's Button_Switch_\w+:", str(c.get("against"))):
            continue
        if len(joins) == 2 and all(len(g) > 1 for g in joins) and sorted(n for g in joins for n in g) == sorted(nums):
            return (f"the symbol names each pin only by its own number, and {c['against']} numbers the pads "
                    f"{' and '.join(','.join(g) for g in joins)} as the two contacts, as the datasheet read does")
    return None


def printed_series(text, word):
    """The text prints '<word> series' (Taiyo Yuden's 'NR series', in KiCad's land description and the maker's PDF):
    the series word as a whole word, in the case given."""
    return bool(word) and bool(re.search(r"(?<![A-Za-z0-9])" + re.escape(word) + r"\s+[Ss]eries\b", str(text or "")))


PEG_TOL = 0.02 + 1e-6            # mm: a locating hole's place, and its drill, by KiCad's land for the series (pegs_alike)


def pegs_alike(a, b):
    """Two .kicad_mod texts have the same locating holes at the same places beside the same copper: turned by one of the
    quarter turns, every pad and every bare hole of the one is one of the other, within PEG_TOL (numbers aside: they are compared elsewhere)."""
    from . import drawing_check as DC
    try:
        both = [[(DC._peg(p), *p[1:5], p[6], p[7]) for p in land_holes(t)] for t in (a, b)]
    except Exception:                                 # noqa: BLE001 -- not readable: not shown
        return False
    if len(both[0]) != len(both[1]) or not any(p[0] for p in both[0]):
        return False
    mid = lambda ps, k: (min(p[k] for p in ps) + max(p[k] for p in ps)) / 2
    A, B = [[(p[0], p[1] - mid(ps, 1), p[2] - mid(ps, 2), *p[3:]) for p in ps] for ps in both]
    for _ in range(4):
        left = list(B)
        for p in A:
            q = next((q for q in left if q[0] == p[0] and all(abs(x - y) <= PEG_TOL for x, y in zip(p[1:], q[1:]))), None)
            if q is None:
                break
            left.remove(q)
        else:
            return True
        A = [(peg, -y, x, h, w, hh, hw) for peg, x, y, w, h, hw, hh in A]
    return False


READ_TOL = CC.PAD_TOL + 1e-6     # mm: how near each pad of KiCad's land must be when it is the only witness of a read


def housing_same(built, kicad, groups=None):
    """KiCad draws the part's housing where the read's land does: at every quarter turn at which the pads are the same (their
    numbers, or with groups what they join: grouped_lands_agree) the courtyards have one centre (BODY_TOL) and the same two sides
    (BODY_SIZE_TOL) about the pads, and the bodies drawn inside them one centre. A land that draws no housing: False. Asked before
    KiCad's land stands in for what the maker's drawing left open (kicad_land_check.witness): pads that look the same
    from either end agree whichever side the read put the housing on, and joined numbers do not say which end it is
    (EVQ-PUL02K, attack 2026-12-23), so a housing that sticks out at one end is not settled this way."""
    turns = []
    try:
        (pa, ha), (pb, hb) = _land_parts(built), _land_parts(kicad)
        fa, fb = ([(b[i] + b[i + 2]) / 2 - (min(p[1 + i] for p in ps) + max(p[1 + i] for p in ps)) / 2 for i in (0, 1)]
                  for t in (built, kicad) for b, ps in [(sexpr.courtyard_bbox(sexpr.parse(t), "F.Fab"), land_holes(t))])
    except Exception:                                 # noqa: BLE001 -- not readable, or a body not drawn: not shown
        return False
    if not ha or not hb:
        return False
    if groups:
        grouped_lands_agree(built, kicad, groups, turns=turns)
    else:
        turns = [t for t in range(4) if _pads_fit(_quarter_turns(pa, ha, t)[0], pb, False) is not None]
    near = lambda a, b, tol: all(abs(x - y) <= tol for x, y in zip(a, b))
    same = lambda h, f: near(h[:2], hb[:2], BODY_TOL) and near(h[2:], hb[2:], BODY_SIZE_TOL) and near(f[:2], fb, BODY_TOL)
    return bool(turns) and all(same(*(_quarter_turns([], x, t)[1] for x in (ha, (*fa, 0, 0)))) for t in turns)


def read_land_agrees(built, text, groups=None):
    """lands_agree with the holes compared too (a read's through-hole land is KiCad's only with KiCad's holes), and for
    a KiCad land that numbers the pads one contact joins alike (1, 1, 2, 2) grouped_lands_agree with the read's joined
    pads (groups: read_joins) -> (True, how) or (False, why). Every
    pad must lie within READ_TOL: this agreement releases a land nothing else has checked, and KiCad's land 0.1 mm away is
    a misread as easily as another drawing of the same part (stress test 2026-12-22)."""
    same, how = lands_agree(built, text, holes=True, tol=READ_TOL)
    if not same and how == "other pad numbers" and groups:
        got = grouped_lands_agree(built, text, groups, tol=READ_TOL)
        if got[0]:
            return got
    return same, how


# a KiCad library of parts whose row of pins may not be counted from the other end though its pads look the same turned
# half round (the wire or the mating part goes in on one side); a bare pin row or socket is the same part turned
TWO_ENDS = re.compile(r"(?:Connector(?!_Pin(?:Header|Socket)_)|TerminalBlock)[^:]*:", re.I)


def series_land_check(cc, built, lands, groups=None):
    """cc: a read's cross-check record (self-checked or unchecked); built: the .kicad_mod text built from the read's
    land; lands: [(ref, .kicad_mod text)] of KiCad's lands for the part's series -> (record, ref, how) with the first
    land that is the same land (lands_agree: every pad's place and size; read_land_agrees with groups, the
    read's joined pads) added as an agreeing independent source, or
    None. Every pad the read placed is compared, so nothing the land stands on is left uncompared (as with the land
    drawing's printed numbers); a disagreement elsewhere in the record is never overruled (only those two statuses
    are taken). A maker-named land of any other kind than a two-pad inductor's (KiCadLibrary.maker_lands: a
    connector, a relay, a switch) must also carry its housing the way the read's land does (housed_alike): such a
    part has an end that matters, and lands_agree alone takes a land numbered from the wrong end as the same land
    turned half round. Nor where the part's own land drawing prints other numbers than the read (land_printed's
    contradicts): lands_agree allows a tolerance, and a misread inside it is still a misread (IHLP1616BZER2R2M11, its
    1.930 mm gap read as the pad width: KiCad's land agreed within 0.08 mm)."""
    if not cc or cc.get("status") not in ("self-checked", "unchecked"):
        return None
    if any(c.get("contradicts") for c in cc.get("checks") or ()):
        return None
    for ref, text, *why in lands:
        same, how = read_land_agrees(built, text, groups)
        joined = same and not lands_agree(built, text, holes=True)[0]   # agreed by the pads KiCad's numbers join
        if same and not str(ref).startswith("Inductor_SMD:") and "device package" not in str(why[0] if why else "") \
                and lands_agree(built, text)[0]:      # (not grouped_lands_agree's: other pad numbers, turns asked there)
            same = housed_alike(built, text, TWO_ENDS.match(str(ref)))[0]
        if same and str(ref).startswith("Crystal:"):  # whatever named the land: the size code, the series, the search
            same = upright_fit(built, text)
        if same:
            rec = {"source": "kicad land", "against": f"KiCad's {ref} ({why[0] if why else 'named after the MPN series'})",
                   "status": "agreed", "compared": ["land"], "agreed": ["pads"], "disagreed": [], "not_compared": [],
                   "how": how, **({"joins": sorted([str(n) for n in g] for g in groups if len(g) > 1)} if joined else {}),
                   **({"pegs": True} if pegs_alike(built, text) else {}),
                   **({"housed": True} if housing_same(built, text, groups if joined else None) else {})}
            out = {k: v for k, v in cc.items() if k not in ("uncompared", "unresolved", "pads")}
            out.update(status="agreed", checks=list(cc.get("checks") or []) + [rec])
            return out, ref, how
    return None


LOGIC_LIBS = ("74xx", "74xGxx", "4xxx")        # KiCad's logic libraries: gate pins drawn with no names


def logic_pins(chain):
    """{pin number: (unit, electrical type, inverted)} of a KiCad symbol's pins, from its '<name>_<unit>_<style>'
    sub-symbols, the plain style only (pin_drawing.logic_names); {} when it cannot be read."""
    out = {}
    try:
        for node in chain[-1]:
            if not (isinstance(node, list) and node[:1] == ["symbol"]):
                continue
            m = re.search(r"_(\d+)_(\d+)$", str(node[1]))
            if m and m.group(2) not in ("0", "1"):       # (a De Morgan style's pins: the plain style is the part's)
                continue
            for it in node[2:]:
                if isinstance(it, list) and it[:1] == ["pin"]:
                    num = next((x[1] for x in it if isinstance(x, list) and x[:1] == ["number"]), None)
                    if num is not None:
                        out[str(num)] = (int(m.group(1)) if m else 0, str(it[1]), str(it[2]) == "inverted")
    except (IndexError, TypeError, ValueError):
        return {}
    return out


def single_gate_names(pins, logic):
    """The ways a one-gate logic symbol's unnamed pins can be called (single_gate_pins): [pins with every name], [] when
    the symbol is not one plain gate: exactly one unnamed output, one or two unnamed inputs, none inverted at the input,
    all of one unit; a tri-state output has an enable among its inputs and is none, nor is a symbol that names a pin
    other than its supplies and no-connects."""
    from . import pin_text as PT
    blank = [n for n, nm in pins if not nm]
    if not blank or any(n not in logic for n in blank) or len({n for n, _ in pins}) != len(pins) or \
            len({logic[n][0] for n in blank}) != 1 or \
            any(nm and not PT.NC.match(nm) and logic.get(n, ("", ""))[1] != "power_in" for n, nm in pins):
        return []
    outs = [n for n in blank if logic[n][1] in ("output", "open_collector")]
    ins = [n for n in blank if logic[n][1] == "input" and not logic[n][2]]
    if len(outs) != 1 or len(ins) not in (1, 2) or len(outs) + len(ins) != len(blank):
        return []
    ways = [("A",)] if len(ins) == 1 else [("A", "B"), ("B", "A")]
    return [[(n, nm or {outs[0]: "Y", **dict(zip(ins, way))}[n]) for n, nm in pins] for way in ways]


LAND_DRILL_TOL = 0.2        # mm: a hole read from the datasheet against KiCad's hole for the same pad (2026-12-09)


def land_holes(text):
    """footprint_bench.numbers' pads of a .kicad_mod text, each with its hole's width and height on the board (a slot
    turned with its pad; 0, 0 for none) -> [[num, x, y, w, h, drill, hole w, hole h]]. ValueError when a hole cannot
    be told (a slot at an odd angle) or the pads do not line up with numbers()' own."""
    from . import footprint_bench as B, footprint_check as FC
    t = sexpr.parse(text)
    out = []
    for p, r in zip(sexpr.find(t, "pad"), FC._pad_rects(t)):
        if not any(str(lay).startswith(("F.", "*.", "F&B.")) for lay in r["layers"]):
            continue                                  # (as numbers(): a B.Cu-only copy is not compared)
        d = sexpr.first(p, "drill") or ["drill"]
        sizes = [float(v) for v in d[1:] if isinstance(v, str) and v != "oval"]
        hw, hh = (sizes[0], sizes[1] if "oval" in d[1:] and len(sizes) > 1 else sizes[0]) if sizes else (0.0, 0.0)
        turned = round(r["rot"] / 90)
        if hw != hh and abs(r["rot"] / 90 - turned) > 1e-6:
            raise ValueError("a slot at an odd angle")
        if turned % 2:
            hw, hh = hh, hw
        if r["num"] or max(hw, hh):
            out.append((r["num"], r["x"], r["y"], hw, hh))
    pads = B.numbers(text)["pads"]
    if len(pads) != len(out) or any(str(p[0]) != str(o[0]) or abs(p[1] - o[1]) > 1e-3 or abs(p[2] - o[2]) > 1e-3
                                    for p, o in zip(pads, out)):
        raise ValueError("the pads' holes do not line up")
    return [list(p) + [o[3], o[4]] for p, o in zip(pads, out)]


def lands_agree(a, b, holes=False, tol=None):
    """Two .kicad_mod texts give the same land: the same pad numbers, each pad's centre and size within LAND_POS_TOL /
    LAND_SIZE_TOL of the other's, after centring both on their pads and turning one by 0 / 90 / 180 / 270 degrees (a
    whole footprint turned is the same land), one pad for one: each pad is paired with the nearest pad of its number
    on the other land not yet taken (of two at one place, the one nearest in size), so a land with a pad of a repeated
    number lying beside its twin and none at its own place is another land (second review 2026-12-09); the nearest
    pad of its number of all must fit too, as before (a guard only: no land compared before is now agreed)
    -> (True, how) or (False, why). holes (the series check of a read's land,
    read_land_agrees; 2026-12-09): each pad's hole too, on both or on neither, its width and height (a slot's both
    sizes, turned with the land) within LAND_DRILL_TOL. The other callers (same_copper, measured_land,
    kicad_land_confirmed) compare the copper only, as before. tol: a closer limit for both, in mm."""
    from . import footprint_bench as B
    try:
        pa, pb = (land_holes(a), land_holes(b)) if holes else (B.numbers(a)["pads"], B.numbers(b)["pads"])
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    if not pa or sorted(str(p[0]) for p in pa) != sorted(str(p[0]) for p in pb):
        return False, "other pad numbers"

    def centred(ps):
        cx = (min(p[1] for p in ps) + max(p[1] for p in ps)) / 2
        cy = (min(p[2] for p in ps) + max(p[2] for p in ps)) / 2
        return [(str(p[0]), p[1] - cx, p[2] - cy, p[3], p[4], p[6] if holes else 0.0, p[7] if holes else 0.0)
                for p in ps]
    A, Bc = centred(pa), centred(pb)
    other_hole = None
    for turn in range(4):
        rot = []
        for n, x, y, w, h, hw, hh in A:
            for _ in range(turn):
                x, y, w, h, hw, hh = -y, x, h, w, hh, hw
            rot.append((n, x, y, w, h, hw, hh))
        worst = 0.0
        ok = True
        taken = set()                                 # each of the other land's pads is taken once
        for n, x, y, w, h, hw, hh in rot:
            cand = [i for i, q in enumerate(Bc) if q[0] == n]
            free = [i for i in cand if i not in taken]
            if not free:
                ok = False
                break
            i = min(free, key=lambda i: (round(abs(Bc[i][1] - x) + abs(Bc[i][2] - y), 3),
                                         abs(Bc[i][3] - w) + abs(Bc[i][4] - h)))
            taken.add(i)
            near = min(cand, key=lambda i: abs(Bc[i][1] - x) + abs(Bc[i][2] - y))
            for q in (Bc[i], Bc[near]):               # the pad taken, and (as before) the nearest of its number
                d = max(abs(q[1] - x), abs(q[2] - y))
                s = max(abs(q[3] - w), abs(q[4] - h))
                if d > (tol or LAND_POS_TOL) or s > (tol or LAND_SIZE_TOL):
                    ok = False
                elif holes and not same_hole(q[5:7], (hw, hh)):
                    other_hole = other_hole or f"pad {n or '(hole)'}'s hole is not KiCad's ({_hole_text(hw, hh)} " \
                                               f"against {_hole_text(*q[5:7])})"
                    ok = False
                if not ok:
                    break
                worst = max(worst, d, s)
            if not ok:
                break
        if ok:
            return True, f"{len(A)} pads within {worst:.2f} mm" + (" with their holes" if holes and any(
                p[5] for p in A) else "") + (f", turned {turn * 90} degrees" if turn else "")
    return False, other_hole or "pads differ by more than 0.15 mm"


JACK_LETTER = {"sleeve": "S", "tip": "T", "ring": "R", "tip switch": "TN", "ring switch": "RN", "sleeve switch": "SN"}


def jack_numbers(mine, theirs, pins, text=""):
    """KiCad letters an audio jack's pads by their contact (S, T, R, and TN, RN, SN for the switches) where the maker
    numbers them, so no pin of a symbol made from the maker's table meets a pad (SJ-3523-SMT-TR). mine: the .kicad_mod built
    from the read's pad table; theirs: KiCad's; pins: the read's [(number, name)]; text: the PDF's text -> ({KiCad's letter:
    the maker's number}, how) or (None, why).

    The two are joined only by place and name together: one way of laying the read's land on KiCad's, and one only, puts
    every pad and hole on its twin (READ_TOL), and there every pad's letter is what the read calls that number. A pad
    the read's pin list does not have may be missing from KiCad's land only where the PDF prints that number as NP."""
    try:
        a, b = land_holes(mine), land_holes(theirs)
    except Exception as e:                            # noqa: BLE001 -- a land that does not read joins nothing
        return None, f"not readable ({type(e).__name__})"
    letters = [str(p[0]) for p in b if str(p[0]).strip()]
    if not letters or len(set(letters)) != len(letters) or not set(letters) <= set(JACK_LETTER.values()):
        return None, "KiCad's pads are not one each of a jack's contacts"
    names = {str(n).strip(): JACK_LETTER.get(" ".join(re.split(r"[\s_-]+", str(s or "").strip().lower()))) for n, s in pins or ()}
    if len(names) != len(pins or ()) or sorted(map(str, names.values())) != sorted(letters):
        return None, "the read's contacts are not the ones KiCad's land has"
    left = [p for p in a if str(p[0]).strip() and str(p[0]).strip() not in names]
    if any(not re.search(rf"(?m)^\s*{re.escape(str(p[0]).strip())}\s+NP\b", str(text or "")) for p in left):
        return None, "the maker's land has a pad KiCad's does not"
    a = [p for p in a if p not in left]
    if len(a) != len(b) or sorted(str(p[0]).strip() for p in a if str(p[0]).strip()) != sorted(names):
        return None, "the two lands have other pads"

    def centred(ps):
        cx, cy = ((min(p[i] for p in ps) + max(p[i] for p in ps)) / 2 for i in (1, 2))
        return [(str(p[0]).strip(), p[1] - cx, p[2] - cy, p[3], p[4], p[6], p[7]) for p in ps]
    A, B_, fits = centred(a), centred(b), []
    for _ in range(4):
        pairs, free = [], list(B_)
        for n, *v in A:
            q = next((q for q in free if bool(q[0]) == bool(n) and all(abs(x - y) <= READ_TOL for x, y in zip(v, q[1:]))), None)
            if q is None:
                break
            free.remove(q)
            pairs.append((n, q[0]))
        else:
            fits.append(pairs)
        A = [(n, -y, x, h, w, hh, hw) for n, x, y, w, h, hw, hh in A]
    if len(fits) != 1:
        return None, "the read's land fits KiCad's in more than one way" if fits else "the read's pads are not where KiCad's are"
    if any(names[n] != k for n, k in fits[0] if n):
        return None, "a pad is at another contact's place"
    return {k: n for n, k in fits[0] if n}, "; ".join(f"{k} is pin {n}" for n, k in sorted(fits[0]) if n)


def same_hole(a, b):
    """Two pads' holes (width, height; 0, 0 for none) are the same: on both or on neither, and both sizes within
    LAND_DRILL_TOL (exactly that far off is within it whatever the sizes: 1e-9 for the floats' rounding, second review
    2026-12-09)."""
    return (max(a) > 0) == (max(b) > 0) and abs(a[0] - b[0]) <= LAND_DRILL_TOL + 1e-9 and \
        abs(a[1] - b[1]) <= LAND_DRILL_TOL + 1e-9


def _hole_text(w, h):
    return "no hole" if not max(w, h) else f"a {w:g} mm hole" if w == h else f"a {w:g} x {h:g} mm slot"


HOLE_TOL = 0.15                        # mm: a hole (each side of a slot) as KiCad drills it and as a datasheet prints it
# mm: how far two neighbouring holes' spacing (the pitch) may differ between the read and KiCad's land. A maker prints
# the pitch KiCad draws, to the hundredth; an inch type and its metric sibling differ by 0.04 mm or more (5.08 / 5.00,
# 7.62 / 7.50, 2.54 / 2.50, 3.96 / 4.00), which LAND_POS_TOL cannot see on a short row (review 2026-12-09 F1). KiCad's
# closest through-hole pitches are 0.02 apart (1.25 / 1.27), and its land files set their holes at the pitch their name
# gives exactly (the 39 through-hole lands of the replay's cache): under 0.02, over a hundredth (review 2 N4)
PITCH_TOL = 0.015
# What a datasheet read says of itself that makes its holes no evidence that a land is the part's (_read_doubt;
# review 2026-12-09 F2, review 2 N3): a value with no source (ds_route.INCOMPLETE), pages cited in any wording ('cited
# pages [9]'), the pitch or a spacing in doubt, a value its own datasheet prints otherwise ('pitch (e) differs from the
# dimension table', 'pin_count 2 differs from the ordering table'). Not the notes of its symbol (review 2 N2: 'symbol:
# pins missing' of a relay numbered 1, 2, 5, 6, 9, 10 says nothing of its holes), nor its cross-check's summary, which
# says what another source agreed with ('cross-check: self-checked only: second read (your assistant) agrees (package
# type, pin count, pitch, ...)' on the same relay; the land is that other source here, and the unresolved entries the
# summary repeats are read from the spec), nor those that find a pitch unusual
# for a package family, which every 5.08 and 7.62 mm read carries ('pitch: 5.08 mm is implausible (unit mislabelled?)',
# 'not a standard pitch': its holes are compared with the land's all the same)
READ_DOUBT = re.compile(r"\bcit\w* pages?\b|\bpitch(?:es)?\b|\bspacing\b|\bdiffers? from\b", re.I)
PITCH_UNUSUAL = re.compile(r"is implausible \(unit mislabelled\?\)|is not a standard pitch|is outside the usual", re.I)
# ... and what it lists as not found (unresolved): the pitch, a spacing, the housing; the hole: datasheet.HOLES_UNREAD
UNREAD_DOUBT = re.compile(r"\bpitch(?:es)?\b|\bspacing\b|\bbody\b|\bhousing\b|\boutline\b", re.I)


def _read_doubt(res):
    """What a datasheet read says of itself that makes its holes no evidence for a land (READ_DOUBT, UNREAD_DOUBT, and
    the hole not found with no drill printed: datasheet.drill_unread, which holds whatever holes_unread does) -> the
    note ('not found: ...' for what it lists as not found), or None."""
    from . import ds_route as DR
    for r in map(str, res.get("needs_review") or ()):
        if re.match(r"\s*(?:symbol|cross-check):", r, re.I):
            continue
        if DR.INCOMPLETE.search(r) or READ_DOUBT.search(r) and not PITCH_UNUSUAL.search(r):
            return r
    spec = res.get("spec") or {}
    for u in map(str, spec.get("unresolved") or ()):
        if UNREAD_DOUBT.search(u) or not spec.get("drill") and D.HOLES_UNREAD.match(u):
            return f"not found: {u}"
    return None


NO_HOLE = "KiCad's land has no hole: its copper is compared, not its holes"     # holes_agree's answer for a surface land
BODY_TOL, BODY_SIZE_TOL = 0.3, 0.6     # mm: where a land's housing (its courtyard) sits about its pads; its two sides


def _land_parts(text):
    """A .kicad_mod as the comparisons below read it -> (pads, housing). pads: [(number, x, y, w, h, hole w, hole h)]
    of the pads on the front or through the board, their places about the middle of all of them; no hole: 0, 0; a slot:
    its two sides as it lies; an unnumbered hole is a mounting hole. housing: the courtyard's centre about that same
    middle and its two sides (x, y, w, h), or None when the land draws none."""
    from . import footprint_check as C
    t = sexpr.parse(text)
    pads = []
    for p, r in zip(sexpr.find(t, "pad"), C._pad_rects(t)):
        if not any(l.startswith(("F.", "*.", "F&B.")) for l in r["layers"]):
            continue                                   # a pad on the back only
        d = sexpr.first(p, "drill")
        dims = [float(v) for v in d[1:] if isinstance(v, str) and v != "oval"] if d else []   # (not its (offset x y))
        dw, dh = (dims[0], dims[-1]) if dims else (0.0, 0.0)
        if round(r["rot"] / 90) % 2:
            dw, dh = dh, dw
        if r["num"] or dw:                             # (a paste-only window is no pad)
            pads.append((str(r["num"]), r["x"], r["y"], r["w"], r["h"], dw, dh))
    if not pads:
        return [], None
    cx = (min(p[1] for p in pads) + max(p[1] for p in pads)) / 2
    cy = (min(p[2] for p in pads) + max(p[2] for p in pads)) / 2
    box = sexpr.courtyard_bbox(t)
    housing = ((box[0] + box[2]) / 2 - cx, (box[1] + box[3]) / 2 - cy, box[2] - box[0], box[3] - box[1]) if box else None
    return [(n, x - cx, y - cy, w, h, dw, dh) for n, x, y, w, h, dw, dh in pads], housing


def _quarter_turns(pads, housing, turns):
    """_land_parts' pads and housing turned by that many quarter turns about the pads' middle."""
    for _ in range(turns):
        pads = [(n, -y, x, h, w, dh, dw) for n, x, y, w, h, dw, dh in pads]
        housing = housing and (-housing[1], housing[0], housing[3], housing[2])
    return pads, housing


def _pads_fit(A, Bp, by_hole, numbered=True, slack=1.0):
    """Every pad of A lies on a pad of Bp of its own, with the same number (numbered), within LAND_POS_TOL -> the
    largest difference, or None. by_hole: a hole lies on a hole of its size (HOLE_TOL; its copper, which a datasheet's
    drilling plan does not print, is not compared) and a surface pad on one of its size (LAND_SIZE_TOL); else every
    pad's copper is compared and no hole, as lands_agree does. slack: a factor on the tolerances."""
    left, worst = list(Bp), 0.0
    for n, x, y, w, h, dw, dh in A:
        cand = [q for q in left if q[0] == n or not numbered]
        if not cand:
            return None
        q = min(cand, key=lambda q: abs(q[1] - x) + abs(q[2] - y))
        left.remove(q)
        d = max(abs(q[1] - x), abs(q[2] - y))
        if by_hole and bool(dw) != bool(q[5]):
            return None                                # a hole against a surface pad
        hole = max(abs(q[5] - dw), abs(q[6] - dh)) if by_hole else 0.0
        size = 0.0 if by_hole and dw else max(abs(q[3] - w), abs(q[4] - h))
        if d > LAND_POS_TOL * slack or hole > HOLE_TOL * slack or size > LAND_SIZE_TOL * slack:
            return None
        worst = max(worst, d, hole, size)
    return worst


def holes_agree(a, b):
    """The land a datasheet read gives (a: the .kicad_mod built from its pad table) and a KiCad land found without the
    read (b) are one through-hole land -> (True, how) or (False, why). What a datasheet prints is compared: every
    pad's number and place (as lands_agree: about the pads' middle, a whole land turned by quarter turns is the same
    land, a mirrored one never), every hole's size in place of its copper (a drilling plan prints no ring, and each
    library sizes it by its own rule), a surface pad's size, and the housing: where the courtyard sits about the pads
    and its two sides (BODY_TOL, BODY_SIZE_TOL). The housing is what tells which way round a land goes where its
    holes do not: a row of holes looks the same turned half round, so there KiCad's housing must sit off the holes'
    middle (or be longer one way) and the read's must sit the same way. Holes under a housing that looks the same
    either way, a read that places no housing, a sibling type with the same holes under another housing (a vertical
    for a horizontal one), a land with no hole at all (lands_agree compares its copper): none agrees."""
    try:
        (pa, ha), (pb, hb) = _land_parts(a), _land_parts(b)
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    if not any(p[5] for p in pb):
        return False, NO_HOLE
    if not pa or sorted(p[0] for p in pa) != sorted(p[0] for p in pb):
        return False, "other pad numbers"
    if not ha or not hb:
        return False, "no housing drawn to tell which way round the land goes"
    fits, elsewhere = [], None
    for turn in range(4):
        A, h = _quarter_turns(pa, ha, turn)
        worst = _pads_fit(A, pb, True)
        if worst is None:
            continue
        if max(abs(h[0] - hb[0]), abs(h[1] - hb[1])) > BODY_TOL or max(abs(h[2] - hb[2]), abs(h[3] - hb[3])) > BODY_SIZE_TOL:
            elsewhere = (f"the pads and holes agree, but the housing does not: the read's is {h[2]:.1f} x {h[3]:.1f} mm, "
                         f"{h[0]:+.2f} / {h[1]:+.2f} mm off the pads' middle, KiCad's {hb[2]:.1f} x {hb[3]:.1f} mm, "
                         f"{hb[0]:+.2f} / {hb[1]:+.2f} mm")
            continue
        fits.append((turn, worst))
    if not fits:
        return False, elsewhere or f"pads or holes differ by more than {LAND_POS_TOL} mm"
    turn, worst = fits[0]
    looks = _looks_turned(pa, ha, pb, hb, turn, True)  # KiCad's holes turned onto themselves: the housing must tell
    if looks:
        return False, looks
    other = _pitch_differs(_quarter_turns(pa, ha, turn)[0], pb)
    if other:
        return False, other
    return True, (f"{len(pa)} pads' numbers, places and holes within {worst:.2f} mm, the holes' pitch the same, the "
                  "housing in the same place" + (f", turned {turn * 90} degrees" if turn else ""))


def _pitch_differs(pa, pb):
    """Two lands' holes (_land_parts' pads; the read's, pa, turned as it lies on KiCad's, pb) at another pitch -> why,
    else None. The holes are paired by number and place, a number on two holes too (two solder pins of one pole;
    review 2 N4: they were left out, and a 5.08 mm part with two pins a pole went on the 5.00 mm land). Each numbered
    hole and its nearest hole of another number, and its nearest hole of its own number, in either land, must lie as
    far apart in the other within PITCH_TOL. A 2-way 5.00 mm land is not a 5.08 mm part's, though each of its holes
    lies within LAND_POS_TOL of the part's, nor a 1.25 mm land a 1.27 mm part's."""
    holes = lambda pads: [(str(p[0]), p[1], p[2]) for p in pads if str(p[0]).strip() and p[5]]
    left, pairs = holes(pb), []
    for a in holes(pa):                                # (holes_agree has found each its own hole of KiCad's)
        cand = [q for q in left if q[0] == a[0]]
        if not cand:
            return None
        b = min(cand, key=lambda q: abs(q[1] - a[1]) + abs(q[2] - a[2]))
        left.remove(b)
        pairs.append((a, b))
    far = lambda p, q: ((p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2) ** 0.5
    for side in (1, 0):                                # the nearest as KiCad's land has it, then as the read's
        for i, (a, b) in enumerate(pairs):
            for own in (False, True):
                near = [q for k, q in enumerate(pairs) if k != i and (q[0][0] == a[0]) == own]
                if not near:
                    continue
                c, d = min(near, key=lambda q: far((a, b)[side], q[side]))
                if abs(far(a, c) - far(b, d)) > PITCH_TOL + 1e-9:
                    what = f"two holes numbered {a[0]}" if own else f"holes {a[0]} and {c[0]}"
                    return (f"{what} are {far(a, c):.2f} mm apart on the read and {far(b, d):.2f} mm on KiCad's "
                            "land: another pitch")
    return None


def housed_alike(a, b, ends=False):
    """Two lands that lands_agree calls the same also carry their housing the same way round: at a turn where every
    pad fits, the courtyards' centres sit within BODY_TOL of each other about the pads -> (True, '') or (False, why).
    For a part with an end that matters (a connector, a relay) on pads that look the same turned half round: a read
    that numbers the pads from the wrong end fits KiCad's land turned, with its housing on the other side. A housing
    longer one way lies the same way too. ends (a connector): where the pads look the same turned, the housing must tell
    the two ways apart by a clear margin, KiCad's and the read's, as holes_agree asks: a terminal block's housing 0.25 mm
    off its pins' middle fitted counted from either end (review 2026-12-22)."""
    try:
        (pa, ha), (pb, hb) = _land_parts(a), _land_parts(b)
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    if not ha or not hb:
        return False, "no housing drawn to tell which way round the land goes"
    for turn in range(4):
        A, h = _quarter_turns(pa, ha, turn)
        if _pads_fit(A, pb, False) is None or max(abs(h[0] - hb[0]), abs(h[1] - hb[1])) > BODY_TOL:
            continue
        long_, kicad = h[2] - h[3], hb[2] - hb[3]
        if long_ * kicad < 0 and min(abs(long_), abs(kicad)) > 0.2:
            continue                                   # a 2.5 x 2.0 body lying 2.0 x 2.5
        if ends and (looks := _looks_turned(pa, ha, pb, hb, turn, False)):
            return False, looks
        return True, ""
    return False, "the pads agree, but the housing sits another way round about them"


def _looks_turned(pa, ha, pb, hb, turn, by_hole):
    """KiCad's pads (pb, hb: _land_parts) lie on themselves turned by some quarters, numbers aside, and its housing or
    the read's (pa, ha, which fit KiCad's at turn) does not tell the two ways apart by a clear margin -> why, else ''."""
    alike = lambda h: max(abs(h[0] - hb[0]), abs(h[1] - hb[1])) <= 2 * BODY_TOL and \
        max(abs(h[2] - hb[2]), abs(h[3] - hb[3])) <= 2 * BODY_SIZE_TOL
    for more in range(1, 4):
        B, hk = _quarter_turns(pb, hb, more)
        if _pads_fit(B, pb, by_hole, numbered=False, slack=2.0) is None:
            continue
        if alike(hk) or alike(_quarter_turns(pa, ha, (turn + more) % 4)[1]):
            return (f"the {'holes' if by_hole else 'pads'} look the same turned {more * 90} degrees and so does the "
                    "housing: they do not tell which way round the land goes")
    return ""


def rest_after_name(mpn, name):
    """The MPN as written after a KiCad name it starts with (normalised: 'BAT54S-7-F' after BAT54S -> '-7-F'), a
    packing code the duplicate check strips left off ('BC847C,215' after BC847 -> 'C'); None when it does not start
    with that name."""
    from .dedupe import DEFAULT_SUFFIXES
    s, nm = str(mpn or ""), norm_mpn(name)
    for p in DEFAULT_SUFFIXES:                        # NXP ,215 / -TR / #PBF: the same part on a reel
        t = re.sub(p, "", s, flags=re.I)
        if t != s and norm_mpn(t).startswith(nm):
            s = t
    if not nm or norm_mpn(s)[:len(nm)] != nm:
        return None
    s, raw = _positions(s, norm_mpn(s))
    return s[raw[len(nm) - 1] + 1:]


def runs_on(mpn, name):
    """The digits an MPN goes on with right after a KiCad name, with no '-', '/' or ',' between: PCA9306DP1 after
    PCA9306DP -> '1'. An ordering suffix starts with a letter or after a mark; a digit there goes on with the name's
    own last word, its package code or its number (NXP's PCA9306DP is SOT505-1 and PCA9306DP1 SOT505-2, 0.9 mm
    narrower over the leads). '' when the rest starts otherwise, the digits are onsemi's reel code cut in two (MBR0520LT + 1G:
    T1G) or the name ends in an x wildcard (BZX84Cxx: the digits are the value the x stands for)."""
    s, nm = str(mpn or "").upper(), str(name or "")
    at = [i for i, c in enumerate(s) if c.isalnum()]
    want = [c for c in nm if c.isalnum()]
    if not want or want[-1] == "x":
        return ""
    g = re.match("(?:SN|MC|CD|HEF|NLV)??" + "".join("[A-Z0-9]" if c == "x" else re.escape(c.upper()) for c in want),
                 "".join(s[i] for i in at))
    if not g:
        return ""
    rest = s[at[g.end() - 1] + 1:]
    if re.match(r"[13]G(?![A-Z0-9])", rest) and want[-1].upper() == "T":
        return ""
    return re.match(r"\d*", rest).group(0)


def other_type_number(mpn, name, texts):
    """The MPN's digits run on from the KiCad name (runs_on): why the two are two type numbers, or '' when the digits
    are only a grade after a package code (ST's M24C02-WMN + 6TP). Two types when nothing but digits follows (DP1), or
    when the part's own datasheet (texts: its pages) prints the KiCad name as a whole word: its ordering table lists
    that name too, beside this part's."""
    digits = runs_on(mpn, name)
    if not digits:
        return ""
    rest = str(rest_after_name(mpn, name) or "")
    if not re.search(r"[A-Za-z]", rest):
        return f"the part number goes on with '{digits}' right after {name}: another type number, not an ordering suffix"
    if texts is None:
        return f"the part number goes on with '{digits}' right after {name}, and no datasheet tells whether that is another type"
    word = re.compile(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9]|[-/.][A-Za-z0-9])", re.I)
    page = next((p for p, t in texts.items() if word.search(str(t or ""))), None)
    return f"the datasheet names {name} as a type of its own (page {page}), beside this part's number" if page else ""


# The makers' ordering codes after a discrete's KiCad name that change neither the die nor the package's pins: a reel
# size and lead-free mark (Diodes Inc. -7 / -13 / -F, onsemi T1G / T3G / G, Fairchild TO-92 BU / TA / TF / TFR / TAR,
# Zetex TA / TC, Vishay -E3 + packing / -GS08) and, for a BJT only, its hFE group (BC847 + A/B/C, BC817 + -16/-25/-40).
# Nothing else: a letter that names another part (BAT54 + S: a series pair, BC847 + W: SC-70, BSS138 + BK, 2N7002 + K)
# does not parse, and such parts keep the free pin-table check and then a person's look.
DISCRETE_LIBS = ("Diode", "Transistor_BJT", "Transistor_FET")
_PACK_TOKEN = r"(?:-(?:7|13)|-F|T[13]G|-?E3(?:[-/]\d{2})?|-?GS(?:08|18)|BU|TAR|TFR|TA|TC|TF)"
_HFE_GROUP = r"(?:[ABC]|-(?:16|25|40))"


# Vishay's SMD MOSFETs: -T1 (7" reel) and then its lead-free / halogen-free mark, always the two together (Si7336ADP-T1-E3)
_VISHAY_REEL = r"-T1-(?:E3|GE3|BE3)"


def discrete_ordering_code(rest, sym_lib):
    """Is rest (rest_after_name) only such codes, for a symbol of library sym_lib (DISCRETE_LIBS)?"""
    r = str(rest or "").upper().strip()
    if not r or sym_lib not in DISCRETE_LIBS:
        return False
    if sym_lib == "Transistor_FET" and re.fullmatch(_VISHAY_REEL, r):
        return True
    grade = f"{_HFE_GROUP}?" if sym_lib == "Transistor_BJT" else ""
    return bool(re.fullmatch(rf"{grade}{_PACK_TOKEN}*G?", r))


def diode_land_numbering(sym_lib, pins, land):
    """A two-pin diode whose pin 1 is the cathode, on a KiCad diode land (D_SOD-123, D_SMA, D_DO-41 ...: pad 1 is the
    cathode, the band end, on every one): its pins are right on that land whatever its ordering suffix says."""
    names = {str(n): str(nm).strip().upper() for n, nm in pins}
    return (sym_lib == "Diode" and len(pins) == 2 and names.get("1") in ("K", "CATHODE") and
            names.get("2") in ("A", "ANODE") and bool(re.match(r"D_", str(land or "").split(":")[-1])))


def powerpak_so8_fits(case, device, land, pins):
    """A part search's case and device package that are both exactly 'PowerPAK SO-8' and KiCad's PowerPAK_SO-8_Single:
    the words do not say single or dual, but the symbol KiCad drew for this very part does: five pins, 1-3 the source,
    4 the one gate, 5 the drain. The names are those words or letters
    whole ('GND' is no gate). 'PowerPAK SO-8 Dual', 'SO-8L', '1212-8' and a symbol with two gates: False."""
    from .eval.score import norm_name
    plain = lambda t: bool(re.fullmatch(r"(?i)PowerPAK\W{0,2}\s*SO-?8", str(t or "").strip()))   # (PowerPAK® SO-8)
    names = {str(n): {"SOURCE": "S", "GATE": "G", "DRAIN": "D"}.get(norm_name(nm), norm_name(nm)) for n, nm in pins or ()}
    return land == "PowerPAK_SO-8_Single" and plain(case) and plain(device) and len(pins or ()) == 5 and \
        names == {"1": "S", "2": "S", "3": "S", "4": "G", "5": "D"}


def pdfium_texts(data, limit=12):
    """The text of a PDF's first pages as pdfium reads it: JST's catalogue sheets are set in a font pypdf gives as
    other characters ('4#1),4' for S2B-PH-K-S)."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(bytes(data))
    try:
        return [pdf[i].get_textpage().get_text_range().replace("\r", "") for i in range(min(len(pdf), limit))]
    finally:
        pdf.close()


# a colour as a housing's code table names it
_COLOUR = r"(?:natural|white|ivory|black|red|blue|green|yellow|gr[ae]y|orange|brown|purple|violet|pink|beige)"


def colour_code(texts, mpn, stem):
    """The MPN is a KiCad land's series name and one more code after a '-' (B2B-PH-K + S; a bracketed plating or label
    code aside), and this datasheet (texts: its pages) says that code is a colour and nothing else: its list of colours
    gives the code ('Color: S...Natural (White)'), the MPN stands in it whole, and the bare series name nowhere as a
    model of its own (then the code would tell two models apart) -> 'S...Natural', else ''. A code that is a digit, a
    boss, a lock, a post length or a reel is in no colour list."""
    m = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
    code = m[len(stem) + 1:]
    text = "\n".join(str(t or "") for t in (texts.values() if isinstance(texts, dict) else texts or ()))
    if not m.startswith(stem.upper() + "-") or not re.fullmatch(r"[A-Z]{1,3}", code):
        return ""
    word = lambda s: re.search(r"(?<![A-Za-z0-9-])" + re.escape(s) + r"(?![A-Za-z0-9]|-[A-Za-z0-9])", text)   # noqa: E731
    if not word(m) or word(stem.upper()):
        return ""
    for block in re.findall(r"(?is)\bcolou?r\s*:(.{0,400})", text):
        got = re.search(r"(?<![A-Za-z0-9-])" + code + r"\s*(?:\u2026|\.{2,}|=|:)\s*(" + _COLOUR + r")", block, re.I)
        if got and got.group(0).startswith(code):
            return got.group(0)
    return ""


def plus_at_pad(kicad_text):
    """The number of the one pad a KiCad land prints its '+' at: every '+' text nearer to that copper pad than to any
    other by twice at least -> '1', or '' (no '+', or no clear pad)."""
    tree = sexpr.parse(kicad_text)
    marks = [t for t in sexpr.find(tree, "fp_text") if len(t) > 2 and str(t[2]).strip() == "+"]
    pads = [p for p in sexpr.pads(tree) if str(p["number"]).strip()]
    got = set()
    for t in marks:
        x, y = (float(v) for v in next(iter(sexpr.find(t, "at")))[1:3])
        near = sorted((math.hypot(p["x"] - x, p["y"] - y), str(p["number"])) for p in pads)
        if len({n for _, n in near}) < 2 or 2 * near[0][0] > min(d for d, n in near if n != near[0][1]):
            return ""
        got.add(near[0][1])
    return got.pop() if len(got) == 1 else ""


def not_plain_header(cell):
    """The part search's measurements (src_dims) of a connector say it is no plain pin header, whatever its description
    leaves out ('CONN HEADER VERT 2POS 2.54MM' of a TE MTA-100: 'Shrouded - 1 Wall', 'Friction Lock'): a wall, a lock
    or key, sockets, SMD or right-angle, positions left out -> the words, else ''."""
    from .search_land import dims
    d = dims(cell)
    plain = {"shrouding": r"Unshrouded", "fastening": r"Push-Pull", "contact": r"Male Pin", "mounting": r"Through Hole",
             "loaded": r"All", "connector": r"Header(?:, (?:Cuttable|Breakaway))?"}
    return next((d[k] for k, rx in plain.items() if d.get(k) and not re.fullmatch(rx, d[k])), "") or d.get("features", "")


def coil_series(token):
    """KiCad's Coilcraft inductor lands carry an upper-case value wildcard: 'XAL4020-XXX' is the XAL4020 series, any
    value (KiCad's lower-case 'xx' wildcards are read by footprint_by_series itself) -> 'XAL4020', else ''."""
    m = re.fullmatch(r"([A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*\d[A-Za-z0-9]*)-X{3}", str(token or ""))
    return m.group(1).upper() if m else ""


def land_named_after(land_ref, mpn, kind, case=""):
    """Is a KiCad footprint picked by name the land of this very part, so no person needs to compare it?
      whole MPN  the footprint's part-number token (the first one, as footprint_by_series reads it) is the whole MPN
                 as the maker writes it, leading zeros and a bracketed plating / packing code aside (JST
                 B2B-XH-A(LF)(SN), Molex 0532610471 = 53261-0471), also after the maker's name
                 (USB_Micro-B_Molex-105017-0001 for 1050170001): KiCad drew it from that part's own drawing;
      series     an inductor line (kind L) on an Inductor_* land, or a crystal on a Crystal land, whose MPN is the
                 series the land is named after + '-' + only a value code (SRR1260-100M, LPS4018-103MRB,
                 ABM3-16.000MHZ-B2-T, ABS25-32.768KHZ-T): one body for the whole series. A crystal's pad count must also be the one the
                 part search's case gives ('2-SMD' for ABM3-2Pin).
      wildcard   a connector land KiCad names with an 'xx' wildcard (USB4105-xx-A): the MPN is that name with letters
                 in the wildcard's places (USB4105-GF-A, a plating code), nothing else.
    No series with an ordering code after it (B2B-PH-K + -S), no name found inside a longer one (282834-2 in
    1-282834-2), no wildcard filled with digits: those stay with a person."""
    lib, _, name = str(land_ref or "").rpartition(":")
    m = re.sub(r"[\s(].*$", "", str(mpn or "").upper().strip())
    flat = re.sub(r"[^A-Z0-9]", "", m).lstrip("0")
    tok = next((t for t in name.split("_") if _pn_token(t)), "")
    if not tok or len(flat) < 5 or lib.startswith("Package_"):
        return False                                   # a generic package (SOIC-8) is named after no maker's part
    if re.search(r"x{2,}", tok):                       # KiCad's own wildcard: 'USB4105-xx-A' is one land for every
        if kind is not None:                           # plating / colour code in those places; filled with letters
            return False                               # only (digits there may count pins or a value)
        rx = "".join(f"[A-Z]{{{len(p)}}}" if re.fullmatch(r"x{2,}", p) else re.escape(p.upper())
                     for p in re.split(r"(x{2,})", tok))
        return bool(re.fullmatch(rx, m))
    if re.sub(r"[^A-Za-z0-9]", "", tok).upper().lstrip("0") == flat:
        return True
    if PIN_FIELD.search(tok) and re.sub(r"[^A-Z0-9]", "", unpad(tok).upper()).lstrip("0") == \
            re.sub(r"[^A-Z0-9]", "", unpad(m)).lstrip("0"):     # KiCad's zero-padded pin count: DF13-02P is DF13-2P
        return True
    maker = re.match(r"([A-Za-z]{2,12})-(?=\d)", tok)          # 'Molex-105017-0001': the maker's name, then its number
    if maker and re.sub(r"[^A-Za-z0-9]", "", tok[maker.end():]).upper().lstrip("0") == flat:
        return True
    if kind == "L" and lib.startswith("Inductor"):
        value = r"(?:\d{3}|\d+R\d+|R\d+)[A-Z]{0,3}"
    elif kind is None and lib == "Crystal":
        pads = re.search(r"-(\d+)Pin$", tok)
        said = re.match(r"\s*(\d+)-", str(case or ""))
        if not (pads and said and pads.group(1) == said.group(1)):
            return False
        value = r"\d+(?:\.\d+)?[MK]HZ(?:-[A-Z0-9]{1,4}){0,3}"       # 16.000MHZ, or a watch crystal's 32.768KHZ
    else:
        return False
    for series in {re.sub(r"(?i)-\d+Pin$", "", tok), tok.split("-")[-1]} | ({coil_series(tok)} if kind == "L" else set()):
        series = series.upper()
        if len(re.sub(r"[^A-Z0-9]", "", series)) >= 4 and re.search(r"[A-Z]", series) and re.search(r"\d", series) \
                and re.fullmatch(re.escape(series) + "-" + value, m):
            return True
    return False


def few_named(v, pins):
    """A pin-table verdict that agreed on fewer than half the symbol's pins (KiCad's 74HC14 names only VCC and GND:
    its twelve gate pins are drawn unnamed) checked too little to release on: unchecked instead."""
    if v.get("status") == "agreed" and 2 * int(v.get("pins") or 0) < len(pins or ()):
        # named_only: the table they agreed in (a logic symbol's gate pins may then be read from its rows:
        # table_gate_pins)
        return {"status": "unchecked", "why": f"the pin table agrees on the {v['pins']} named pins only, of "
                                              f"{len(pins)} (the rest are drawn without names)",
                "named_only": {k: v[k] for k in ("page", "column", "pins", "where") if k in v}}
    return v


def _agreeing_table(text, pins, named, col, skip=()):
    """The text table a pin check agreed in (table_gate_pins, one_left_by_elimination): rows as wide as each other in
    which every one of `named` is exactly one row with its number in column `col` (a pinout drawing's text on the
    same page, '5 VCC', is rows of another width), on to the rows next to them as wide, never past where another
    table starts (pin_text._breaks). A row of another width inside it refuses, unless it is a no-connect row or
    names one of `skip`. Its column must print each number once and only pins the symbol has.
    -> ({rows, span [(name, row)], wide, lo, hi, seen {number: name}, cell, name, region [rows of that table's part
    of the page]}, '') or (None, why)."""
    from . import pin_text as PT
    rows = PT._rows(text)
    width = lambda k: len(rows[k][1])
    cell = lambda k, c: [x for x in PT._numbers(rows[k][1][c][1]) if x] if c < width(k) else []

    def name(k):
        cells, nums = rows[k]
        before = [w for w in cells[:nums[0][0]] if w not in PT.EMPTY]
        return "".join(before) if before else "".join(cells[nums[-1][0] + 1:][:1])
    # the table: rows as wide as each other in which every named pin is exactly one row with its number in the column
    # (a pinout drawing's text on the same page, '5 VCC', is rows of another width)
    at = {n: [k for k in range(len(rows)) if PT.norm_name(nm) in PT._row_names(*rows[k]) and n in cell(k, col)]
          for n, nm in named}
    fit = [w for w in sorted({width(k) for ks in at.values() for k in ks})
           if all(len([k for k in ks if width(k) == w]) == 1 for ks in at.values())]
    if len(fit) != 1:
        return None, (f"the named pins are not each one row of one table in column {col + 1}" if not fit else
                      "the named pins agree in rows of two widths: which is the table is not in the text")
    wide = fit[0]
    hit = [k for ks in at.values() for k in ks if width(k) == wide]
    cut = PT._breaks(text, rows)
    part = lambda k: sum(1 for b in cut if b <= k)
    if len({part(k) for k in hit}) != 1:
        return None, "the named pins agreed in two tables of the page"
    lo, hi = min(hit), max(hit)
    while lo > 0 and width(lo - 1) == wide and part(lo - 1) == part(hit[0]):
        lo -= 1
    while hi + 1 < len(rows) and width(hi + 1) == wide and part(hi + 1) == part(hit[0]):
        hi += 1
    span = []
    for k in range(lo, hi + 1):
        if width(k) != wide:
            if PT.NC.match(name(k)) or PT._NC_ROW.match(name(k)) or PT.norm_name(name(k)) in skip:
                continue                      # 'NC 5 Not connected': another column's no-connect (its dashes lost)
            return None, f"the table's row '{' '.join(rows[k][0][:4])}' cannot be placed in its columns"
        span.append((name(k), k))
    have, seen = {n for n, _ in pins}, {}
    for nm, k in span:
        for x in cell(k, col):
            if x in seen:
                return None, f"column {col + 1} prints pin {x} twice ({seen[x]}, {nm})"
            if x not in have:
                return None, f"column {col + 1} prints pin {x} ({nm}), which the symbol does not have"
            seen[x] = nm
    region = [k for k in range(len(rows)) if part(k) == part(hit[0])]     # (the rows between two table starts)
    return {"rows": rows, "span": span, "wide": wide, "lo": lo, "hi": hi, "seen": seen, "cell": cell, "name": name,
            "region": region}, ""


CONTINUED = re.compile(r"(?i)\bcontinued\b|\bcont['’]d\b")   # 'Table 5-1. Pin Functions (continued)', '(cont'd)'


def one_left_by_elimination(text, pins, left, col, types):
    """K1 ELIMINATION: every pin of the symbol but one (`left`) agrees with a text pin table, and that table prints the
    one left on its own row with a dash where its number goes (TI's SN74HC595 table prints 'VCC - 20 -': the dash in
    its SOIC column is in the maker's table itself, an error of the table, not a number the text layer lost). The
    number is then the one the column leaves out. Accepted only when:
      - the pin left is a supply (KiCad type power_in: a package never leaves its supply out, so the dash cannot mean
        'not in this package', as it may for any other pin) and has a name; every other pin is named;
      - the other pins make one table in that column (_agreeing_table), printing every other pin number once;
      - the left pin's number is the one number of the symbol the column does not print, and no other row of the
        page (any width, before or after the rows that agree, past a blank line or a heading) prints it: in that
        column for a row of the table's region as wide, in any cell for a row of another width or outside the region.
        A number alone on its line is no row (_rows), so a wrapped cell's lone number is not seen: TI's own
        SN74HC595 page prints such a lone '16' (the NC row's other column) inside the table, so that cannot be closed
        here; a table continued on the next page is refused by Run.eliminated_pin;
      - the table has exactly one row for the left pin's name, next to or inside it, that prints a dash in that
        column (its cells after the name a dash or a number each);
      - no row of the page names it with another number of this part (any number up to the symbol's highest).
    types: {pin number: KiCad electrical type}. -> (number, how) or (None, why)."""
    from . import pin_text as PT
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    n0, nm0 = str(left[0]).strip(), str(left[1] or "").strip()
    if not text or (n0, nm0) not in pins or not nm0 or PT.NC.match(nm0):
        return None, "no pin left with a name"
    if [n for n, _ in pins].count(n0) != 1 or (types or {}).get(n0) != "power_in":
        return None, f"{nm0}={n0} is not a supply pin (a package may leave any other pin out)"
    named = [(n, nm) for n, nm in pins if n != n0]
    if len(named) < 3 or any(not nm or PT.NC.match(nm) for _, nm in named):
        return None, "the other pins are not all named"
    target = PT.norm_name(nm0)
    got, why = _agreeing_table(text, pins, named, col, skip={target})
    if not got:
        return None, why
    rows, seen, wide = got["rows"], got["seen"], got["wide"]
    have = {n for n, _ in pins}
    if n0 in seen or set(seen) != have - {n0}:
        return None, f"column {col + 1} does not print every other pin once and leave {n0} out"
    lead = lambda c: next((j for j in range(1, min(len(c), 3) + 1) if PT.norm_name("".join(c[:j])) == target), None)
    mine = [k for k in range(len(rows)) if target in PT._row_names(*rows[k]) or lead(rows[k][0])]
    near = [k for k in mine if got["lo"] - 1 <= k <= got["hi"] + 1]
    if len(near) != 1:
        return None, f"the table has no one row for {nm0}"
    cells = rows[near[0]][0]
    j = lead(cells)
    slots = cells[j:j + wide] if j else []
    if len(slots) < wide or not all(c in PT.EMPTY or PT._CELL_NUM.match(c) for c in slots) or slots[col] not in PT.EMPTY:
        return None, f"{nm0}'s row ('{' '.join(cells[:5])}') does not print a dash in column {col + 1}"
    for k in range(len(rows)):    # no other row of the page prints the number left, before or after the rows that
        if k in mine:             # agree: in the column for a row of the table's region as wide; in any cell for a
            continue              # row of another width (its dashes are no cells, so which cell is that column is not
        #                           in the text) or outside the region (another table, a line after a gap or a heading)
        inside = k in got["region"] and len(rows[k][1]) == wide
        nums = got["cell"](k, col) if inside else [x for _, c in rows[k][1] for x in PT._numbers(c)]
        if n0 in nums:
            return None, f"the table's row '{' '.join(rows[k][0][:4])}' prints {n0} too"
    most = max([int(n) for n in have if n.isdigit()] or [0])
    other = sorted({x for k in mine for _, c in rows[k][1] for x in PT._numbers(c)
                    if x.isdigit() and int(x) <= most and x != n0}, key=int)
    if other:
        return None, f"the page prints {nm0} with {', '.join(other)} too"
    return n0, (f"the table prints {nm0}'s row with a dash in that column, and {n0} is the one pin number the column "
                f"leaves out ({nm0}={n0} by elimination: a package never leaves its supply out)")


def table_gate_pins(text, pins, logic, col):
    """K1 LOGIC-TEXT: KiCad's logic symbols (LOGIC_LIBS) draw the gates' pins without names, so a datasheet's pin table
    can agree on VCC and GND only (few_named). Their names are then read from the SAME table: its rows on that page
    (from the rows VCC / GND agreed in, on to the rows next to them as wide, never past where another table starts),
    the same number column, and fitted to the symbol gate by gate (pin_drawing.logic_names: each output is its gate's
    Y, each input an A / B of the same gate, one gate number per unit). Refused when:
      - a named pin is not one row of that table in that column, or the rows are not one table;
      - a row inside the table cannot be placed in its columns (another width), unless it is a no-connect row;
      - the column prints a number twice, or a number the symbol has no pin for, or leaves a gate pin out;
      - another column of the same size (no number above the symbol's highest pin, no ball names: not plainly
        another package) gives any row another number, except an A or a B moved to another input of its own gate,
        neither pin inverted (an AND's two inputs are the same either way; pin_drawing.logic_names does not tell A
        from B either; an enable '/OE' exchanged with the A is not that);
      - the labels do not fit the gates (an output printed on an input pin, an enable with no bar, a mux's S), or a
        tri-state output's unit has two inputs labelled A / B (an enable called B: which pin enables is not said).
    -> (pins with the gate pins named, '') or (None, why). Code only, from the PDF's text layer: no model, no cost."""
    from . import pin_text as PT, pin_drawing as PD
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    logic = logic or {}
    blank = [n for n, nm in pins if not nm and n in logic]
    named = [(n, nm) for n, nm in pins if nm and not PT.NC.match(nm)]
    if not text or not blank or len(named) < 2:
        return None, "no unnamed gate pins, or no table"
    if len(set(blank)) != len(blank):
        return None, "the symbol gives a gate pin twice (a body style's copy): its pins are to be read once"
    got, why = _agreeing_table(text, pins, named, col)
    if not got:
        return None, why
    span, seen, cell, wide = got["span"], got["seen"], got["cell"], got["wide"]
    have = {n for n, _ in pins}
    if any(len(cell(k, col)) != 1 for nm, k in span if any(x in blank for x in cell(k, col))):
        return None, f"a gate's row prints more than one pin in column {col + 1}"
    mapping = {n: seen[n] for n in blank if n in seen}
    if len(mapping) != len(blank):
        return None, f"column {col + 1} leaves pin {next((n for n in blank if n not in seen), '?')} out"
    most = max(int(n) for n in have if n.isdigit()) if any(n.isdigit() for n in have) else 0
    for c in range(wide):
        vals = [x for _, k in span for x in cell(k, c)]
        if c == col or any(not x.isdigit() or int(x) > most for x in vals):
            continue                          # (another package: ball names, or more pins than the symbol's)
        for nm, k in span:
            a, b = cell(k, col), cell(k, c)
            if set(a) == set(b):
                continue
            m = PD.LOGIC_LABEL.fullmatch(nm.upper())
            if m and m.group(2) in ("A", "B") and len(a) == len(b) == 1 and a[0] in logic and b[0] in logic \
                    and logic[a[0]][:2] == logic[b[0]][:2] and logic[a[0]][1] == "input" \
                    and not logic[a[0]][2] and not logic[b[0]][2]:
                continue                      # an input moved to the other plain input of its own gate
            return None, (f"column {c + 1} prints {nm} on pin {', '.join(b) or 'none'}, column {col + 1} on "
                          f"{', '.join(a)}: which column is this part's package is not in the text")
    out = PD.logic_names(pins, mapping, logic)
    if any(not nm for n, nm in out if n in blank):
        return None, f"the table's labels ({', '.join(f'{mapping[n]}={n}' for n in blank)}) do not fit the " \
                     "symbol's gates (each output its gate's Y, each input an A / B)"
    def letter(n):                            # a label's A / B / Y / OE, its marks left out (as logic_names reads it)
        m = PD.LOGIC_LABEL.fullmatch(re.sub(r"[~/#{}\\\u0305]|_N$", "", str(mapping.get(n) or "").upper()))
        return m.group(2) if m else ""
    for u in {logic[n][0] for n in blank if logic[n][1] in ("tri_state", "tristate")}:
        ab = [n for n in blank if logic[n][0] == u and logic[n][1] == "input" and letter(n) in ("A", "B")]
        if len(ab) > 1:                       # a tri-state unit's inputs are an enable and one data input
            return None, (f"the table labels a tri-state output's two inputs {' and '.join(mapping[n] for n in ab)}: "
                          "which one enables the output is not in the text")
    return out, ""


DO214_LAND = re.compile(r"D_SM[ABC](?:[-_].*)?")   # KiCad's DO-214 lands (SMA / SMB / SMC, hand-soldering and other variants)
# Package spellings pin_text.package_words does not read, as words it does (review 2026-12-09, LOW 6): D-PAK, D2-PAK,
# I-PAK (TO-251), the flat SMA (SMAF, SMA-FL: DO-221AC) and SMA / SMB / SMC as their DO-214 codes; any other '...PAK'
# word (PPAK, LFPAK, PowerPAK) is read as a package name of its own.
CELL_SPELLINGS = [(re.compile(r"(?i)(?<![A-Za-z0-9])(?:" + a + r")(?![A-Za-z0-9])"), b) for a, b in (
    (r"D-PAK", "DPAK"), (r"D(?:2|²)-?PAK", "D2PAK"), (r"I-?PAK", "TO-251"), (r"SMA-?F|SMA[- ]?FL", "DO-221AC"),
    (r"SMA(?:-?2|J)?", "DO-214AC"), (r"SMB(?:-?2|J)?", "DO-214AA"), (r"SMC(?:-?2|J)?", "DO-214AB"))]
PAK_WORD = re.compile(r"(?i)(?<![A-Za-z0-9])([A-Z0-9]{0,8}PAK)(?![A-Za-z0-9])")


def cell_names_other_package(cell, land):
    """A BOM cell (footprint, KiCad footprint, description, value) that names a package family or a lead count that
    is not the land's own -> that package as read ('SOD123FL', 'DPAK', 'SOT223-4'), or ''. The land readers
    (case_land, _lands_named) know the standard spellings only; pin_text.package_words reads the families in any
    spelling ('DPAK-3', 'TO-252-3', '8-SOIC', 'DO-214-AC'), after CELL_SPELLINGS. The land's own names are
    pin_text.own_packages' (SOT-223-3_TabPin2: SOT223, TO261, TO261AA, SC73 with 3 leads) and, for a diode land,
    the DO-214 code stdparts files it under (D_SMC: DO214AB). The count is the land's own: a cell that counts a tab
    as a lead ('SOT-223-4') names another count and holds the part."""
    from . import pin_text as PT, stdparts as SP
    land = str(land or "").split(":")[-1]
    text = str(cell or "")
    for rx, to in CELL_SPELLINGS:
        text = rx.sub(to, text)
    mine, count = PT.own_packages([land])
    mine = mine | {w for k, v in SP.DIODE_ALIASES.items() if v == land for w, _ in PT.package_words(k)}
    said = PT.package_words(text) | {(m.group(1).upper(), None) for m in PAK_WORD.finditer(text)}
    for w, n in sorted(said, key=str):
        if w not in mine or (n is not None and count is not None and n != count):
            return w + (f"-{n}" if n else "")
    return ""


# a footprint cell that says which SO body it means and no size: 'SOIC-16W', '16-SOICW', 'SO-16 (Wide)', 'SOIC-16_NB'
_SO_WIDE, _SO_NARROW = (re.compile(rf"(?i)SO(?:IC|P)?[-_ ]?(?:\d{{1,2}}[-_ (]*)?{word}(?![A-Z])") for word in ("W(?:B|ide)?", "N(?:B|arrow)?"))

# how a part sits on the board, as a land's name (TO-220-3_Vertical, TO-220-3_Horizontal_TabDown) or a BOM's cell
# ('TO-220 standing', 'TO-126 horizontal', 'DIP-4 gull wing') says it: one package, but not one land
_SITS = {k: re.compile(rf"(?i)(?<![a-z])(?:{w})(?![a-z])") for k, w in (
    ("up", r"vert(?:ical)?|upright|standing|stehend"), ("flat", r"horiz(?:ontal)?\d?|lying|liegend|tab ?(?:up|down)"),
    ("tab up", r"tab ?up"), ("tab down", r"tab ?down"), ("smd", r"smd|smt|gull ?wings?|surface ?mount(?:ed)?"),
    ("holes", r"tht|thru ?hole|through ?hole"))}


def _sits_another_way(cell, land):
    """True when a cell and a KiCad land's name do not say one way to mount the part: standing against lying, tab up
    against tab down (the pins' order turns round), leads bent for surface mount against holes. A TO-220 whose cell
    says nothing stands (EasyEDA's 'TO-220-3_L10.0-W4.5-P2.54-L'): a lying land, with its screw hole, must be asked for."""
    from . import stdparts as SP
    a, b = ({k for k, rx in _SITS.items() if rx.search(re.sub(r"[\W_]+", " ", t))} for t in (cell, land))
    lib = str(SP.kicad_names().get(land) or "")
    b |= {"holes"} if lib.endswith("_THT") or lib in ("Package_DIP", "Package_SIP") and not land.startswith("SMDIP") \
        and "SMDSocket" not in land else {"smd"} if lib.endswith("_SMD") else set()
    if lib.endswith("_THT") and land.startswith("TO-") and "flat" not in b:
        b.add("up")                                              # (TO-92_Inline: a TO land that says nothing stands)
    return any(x in a and y in b or y in a and x in b for x, y in (("up", "flat"), ("tab up", "tab down"), ("smd", "holes"))) \
        or "flat" in b and "flat" not in a and land.startswith("TO-")


def _sizes_said(text):
    """Every length in mm a cell or a land's name gives: '5x5mm', '4 x 4', EasyEDA's 'L4.5-W3.0', '208mil', '4.4 mm'."""
    t = re.sub("_", " ", text)
    out = [float(x) for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?) ?[x\u00d7*] ?(\d+(?:\.\d+)?)(?![\d.])", t, re.I) for x in m.groups()]
    out += [float(m.group(1)) for m in re.finditer(r"(?<![A-Za-z0-9])[LW](\d+(?:\.\d+)?)(?=-|mm|$)", t)]
    return out + [float(m.group(1)) * (0.0254 if m.group(2).lower() == "mil" else 1)
                  for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?) ?(mm|mil)(?![a-z])", t, re.I)]


# a package's name that comes with several counts of leads: a family (SOIC, TSSOP), an outline with a number of its own (SOT-23, SC-70, TO-252; NXP's SOT96-1 is one name)
_FAMILY = rf"(?:{'|'.join(sorted(_FAMILY_KIND, key=len, reverse=True))}|[A-Z]{{0,4}}(?:SO[PJF]?|QF[NP]|DFN|SON|DIP|LCC|[BL]GA|CSP)|ML[FP]Q?|D2?PAK)(?![A-Za-z])"
_NUMBERED = (r"(?:SOT-?(?!23|89|223)\d{2,4}-[1-4](?!\d)|(?:T?SOT[-_ ]?\d{2,4}|TO-\d{1,3}|(?-i:TO)[_ ]?\d{2,3}|SC[-_ ]?\d\d)(?:[A-Z]{1,2}(?![A-Z0-9])|(?!\d)))")
_OUTLINE = rf"(?:{_FAMILY}|{_NUMBERED})"
_NO_SIZE = r"(?![\d.]|[ _]?(?:mm|mils?|[x\u00d7*] ?\d))"
_COUNTS = [(re.compile(rx, re.I), to) for rx, to in (
    (rf"(?<![A-Z0-9])({_OUTLINE})[-_ ]?(\d{{1,3}})\s*(?:/|&|\bor\b|\band\b)\s*(\d{{1,3}}){_NO_SIZE}", r"\1-\2 / \1-\3"),               # 'TSSOP-20/28'
    (rf"(?<![\w.-])(\d{{1,3}})\s*(?:/|&|\bor\b)\s*(\d{{1,3}})[-_ ]?({_OUTLINE})(?![A-Z0-9])", r"\3-\1 / \3-\2"),                     # '20/28-TSSOP'
    (rf"(?<![A-Z0-9])({_OUTLINE})-?(\d{{1,3}})(?!W(?![A-Z])|mm|mil|x\d)[A-Z]{{1,4}}(?![A-Z0-9])", r"\1-\2"),                          # 'MSOP-8L', 'SOIC-8N'
    (rf"(?<![A-Z0-9])({_OUTLINE})\s*(?:\(\s*(\d{{1,3}})\s*\)|/(\d{{1,3}}){_NO_SIZE})", lambda m: f"{m[1]}-{m[2] or m[3]}"),            # 'MSOP (8)', 'MSOP/8'
    (rf"(?<![\w.-])(\d{{1,3}})[ _]({_OUTLINE})(?![A-Z0-9]|[-_ ]?\d)", r"\2-\1"))]                                                     # '8 MSOP'
_LEADS_SAID = re.compile(r"(?i)(?<![A-Z0-9.])([2-9]|[1-9]\d{1,2})[-_ ]?(?:L(?:DS?|EAD(?:S|ED)?)?|P(?:INS?)?)(?![A-Z0-9]|\s*\+\s*tab)[-_ ,]*")
_NO_COUNT = re.compile(rf"(?i)(?<![A-Z0-9])({_OUTLINE})(?![A-Z0-9]|[-_ ]?\d)")


def _plain_counts(text):
    """A text with every count of leads it gives beside a package's name written so that _families_named and package_words read it: 'MSOP-8L', '8LD MSOP',
    'MSOP (8)', '8-lead MSOP', 'MSOP, 8 pins' as 'MSOP-8', '20/28-TSSOP' as 'TSSOP-20 / TSSOP-28'. Those two take a bare count only, and a name whose count
    they do not read names every count (review of #535)."""
    for rx, to in _COUNTS:
        text = rx.sub(to, text)
    said = list(dict.fromkeys(_LEADS_SAID.findall(text)))
    if not said:
        return text
    rest = _LEADS_SAID.sub(" ", text)
    named, n = _NO_COUNT.subn(lambda m: " / ".join(f"{m[1]}-{k}" for k in said), rest)
    first = re.search(rf"(?i)(?<![A-Z0-9]){_OUTLINE}", rest)
    return named if n else rest + "".join(f" / {first[0]}-{k}" for k in said) if first else text


def _counts_beside(text):
    """(the counts of leads a text gives beside a package's name, the bare numbers in it that are no size, no rating and no name's own): 'SOT-23-5' gives 5,
    'SOIC - 14' gives none and holds 14."""
    fam, num = "\x01", "\x02"                                                # (a character no text has, for each name)
    text = re.sub(rf"(?i)(?<![A-Z]){_NUMBERED}", num, re.sub(rf"(?i)(?<![A-Z]){_FAMILY}", fam, text.replace("_", " ")))
    said = [m[m.lastindex] for m in re.finditer(
        rf"{fam}[-. ]?(\d{{1,3}})(?=W?(?![A-Za-z0-9])){_NO_SIZE}|{num}[-. ]?(\d{{1,2}})(?![A-Za-z0-9]){_NO_SIZE}"
        rf"|(?<![A-Za-z0-9.{fam}{num}-])(?:(\d{{1,3}})[- ]?(?={fam})|(\d{{1,2}})[- ]?(?={num}))", text)]
    bare = re.findall(rf"(?<![A-Za-z0-9.,@x\u00d7*])(?<![A-Za-z]-)(?<![x\u00d7*] )([2-9]|[1-9]\d{{1,2}})(?![A-Za-z0-9]| ?=){_NO_SIZE}(?! ?(?:[VAW%\"\u00b0]|[kMG]?Hz)(?![a-z]))", text)
    return {int(n) for n in said}, {int(n) for n in bare if len(n) < 3 or fam in text}


def _other_count(text, land):
    """True when a text (_plain_counts) gives a count of leads that is not this land's ('SOT-223-5' on the one with three and a tab), or gives none and holds a
    bare number that no reader here explains ('SOIC - 14'). A tab and an exposed pad are counted by one maker and not by the next."""
    from . import stdparts as SP
    if not re.search(_OUTLINE, land):
        return False
    own, pads = _counts_beside(_plain_counts(land))[0], SP.spec_pins(land)
    fits = own | {pads} - {None}
    if re.search(r"(?<![A-Z])(?:SOT-?(?:223|89)|TO-?(?:25[12]|26[1-8])|D2?PAK)", land):
        fits |= {n + k for n in own for k in (1, -1)} or {n - 1 for n in fits}
    elif re.search(r"-\dEP(?:_|$)", land):
        fits |= {n + 1 for n in fits}
    said, bare = _counts_beside(text)
    return bool(fits and (said or bare) - fits)


def _other_width(text, land):
    """True when a text says another body width than a small outline's land has: 'SOIC-16W', 'SOIC-16 7.5mm' on the 3.9 mm one."""
    mine = _families_named(land)
    if not mine or mine[0][0] != "SO" or not mine[0][2]:
        return False
    wide, has = mine[0][2] >= (5 if mine[0][1] == 8 or re.search(r"\dW_", land) else 7), _sizes_said(land)     # (wide is 7.5 mm; a SOIC-8W and KiCad's own 16W may be 5.3)
    return bool((_SO_NARROW if wide else _SO_WIDE).search(text)) or \
        bool(has) and any(min(abs(x - y) for y in has) > 0.3 for x in _sizes_said(text) if x > 3.5)      # (no pitch, no height)


def cell_names_land(cell, land, kind=None):
    """True when a BOM's footprint cell names this KiCad land's package, however little it says: the land's own name
    with or without its library, the same land written another way (altium_export.lands_differ), its hand-solder or
    thermal-via copy, or only the family and the lead count ('DIP-28' for DIP-28_W7.62mm, '20-SSOP' for
    SSOP-20_3.9x8.7mm_P0.635mm). A size, a pitch or an exposed pad the cell does give must be the land's. False for a
    cell that names another package, and for one no reader here finds a package in."""
    from . import pin_text as PT, stdparts as SP
    from .altium_export import POWER_LAND, _distributor_alias, _ipc_land, lands_differ
    from .kicad_index import EP_FAMILY, EP_HINT, EP_NAME
    land, said = (plain_land(str(t or "").split(":")[-1].strip(" `")) for t in (land, cell))
    if not land or not said or max(len(land), len(said)) > SP.TEXT_MAX:
        return False
    if _sits_another_way(said, land):
        return False
    if _other_count(_ipc_land(said) or _plain_counts(said), land):
        return False
    if _other_width(said, land):
        return False
    if not lands_differ(land, said):
        return True
    diode = kind in ("D", "LED") or land.startswith("D_")
    if any(SP.POWER_PKG.search(t) or POWER_LAND.search(t) for t in (land, said)):
        return land in _lands_named(said, diode, kind="D" if diode else kind)     # 'PowerPAK SO-8' is no SOIC-8: its drain
    said = _ipc_land(said) or _distributor_alias(said)                            # pad lies under the body
    has, mine = _sizes_said(land), _families_named(land)
    if has and any(min(abs(x - y) for y in has) > 0.3 for x in _sizes_said(said)):
        return False                                    # '3x3mm' on the 2.5 mm LGA, '208mil' on the 3.9 mm SOIC
    # KiCad's P0.5mm (0.4 and 0.45 mm are made too), W7.62mm (a DIP's rows), EP4x4mm; EasyEDA's P0.50, EP4.0
    for mark, near in ((r"P({n})(?:mm)?(?![\d.])", 0.02), (r"W({n})mm", 0.06), (r"EP({n})(?!\d)", 0.06), (r"EP{n}x({n})", 0.06)):
        rx = r"(?<![A-Za-z0-9.])" + mark.replace("{n}", r"\d+(?:\.\d+)?")
        a, b = (re.search(rx, re.sub("[-_]", " ", t)) for t in (land, said))
        if a and b and abs(float(a.group(1)) - float(b.group(1))) > near:
            return False
    if land in _lands_named(said, diode, kind="D" if diode else kind, may=True):
        return True
    theirs = _families_named(said)
    if mine and theirs:
        fam, pins, width, body = mine[0]
        own = _FAMILY_KIND.get(re.match(r"[A-Za-z]*", land).group(0).upper())     # (KiCad's TSSOP-10_3x3mm is the MSOP body,
        for f, n, w, b in theirs:                       # its SSOP-20_3.9x8.7mm the QSOP: a cell may use the land's own word)
            if n != pins or f != fam and (w or f != own) \
                    or w and width and abs(w - width) > 0.2 or b and body and any(abs(x - y) > 0.2 for x, y in zip(b, body)):
                return False
        pad = [bool(EP_NAME.search(t) or EP_HINT.search(t) or EP_FAMILY.search(t)) for t in (land, said)]
        return pad[0] == pad[1] or fam in ("QFN", "DFN") and not pad[1]     # (a bare 'QFN-20' does not say it has no pad)
    names, count = PT.own_packages([land])
    count, words = count or SP.spec_pins(land), PT.package_words(said)
    return bool(words) and all(w in names and (n is None or n == count) for w, n in words)


def search_case(row):
    """The part search's case text for this exact MPN (DigiKey / Mouser): '' when several makers sell the MPN (a
    clone's case is not this part's) or no case was given."""
    from . import stdparts as SP
    if row.get("src_several") or easyeda_case(row):   # (EasyEDA's own CAD label is no listing: easyeda_case)
        return ""
    return SP.case_text(row.get("src_package"), row.get("src_description")) or ""


STANDARD_CONTACTS = ("Connector_USB", "Connector_HDMI")   # lands whose pads carry the interface standard's contact names
CARD_SYMBOL = re.compile(r"(?i)card|\bSIM\b|_SIM")              # KiCad's memory card / SIM socket symbols (Micro_SD_Card)
# a memory card's / SIM's own contacts and the shield, as KiCad's card symbols name them (an allow-list, second review
# 2026-12-09: a deny-list of detect / protect / switch names let through any name it had not heard of)
CARD_CONTACTS = {"DAT0", "DAT1", "DAT2", "DAT3", "CD/DAT3", "DAT3/CD", "CMD", "CLK", "VDD", "VSS", "VCC", "GND", "RST",
                 "VPP", "I/O", "SH", "SHIELD", "SHELL"}


def card_extra_pin(name):
    """A card socket symbol's pin that is none of the card's own contacts nor the shield (CARD_CONTACTS): a card
    detect, write protect or switch contact (DET, CARD_DETECT, WRITE_PROTECT, CSW, ~{CD}), and any other name; a card
    contact that also detects (DAT3/CD) is the card's own."""
    return str(name or "").strip().upper() not in CARD_CONTACTS


def one_contact(desc, land):
    """A switch with one contact (SPST): its description says so, or KiCad's land for it does in its own name
    (SW_SPST_B3U-1000P), and neither says another arrangement (SPDT, DPST ...)."""
    said = f"{desc or ''} {str(land or '').replace('_', ' ')}"
    return bool(re.search(r"\bSPST\b", said)) and not re.search(r"\b(?:SPDT|DPST|DPDT|SP[2-9]T|(?!1P1T)\dP\dT)\b", said)


def tvs_direction(row):
    """'bidirectional' / 'unidirectional' when the part search's parameters for this exact MPN give one TVS channel
    of that kind and none of the other (DigiKey 'Bidirectional Channels: 1'), else ''. A part with several channels
    is an array, not a two-pin diode."""
    from .search_land import dims
    d = dims(row.get("src_dims"))
    uni, bi = d.get("tvs_uni", ""), d.get("tvs_bi", "")
    if bi == "1" and not uni:
        return "bidirectional"
    if uni == "1" and not bi:
        return "unidirectional"
    return ""


# the card a socket takes, as a listing or KiCad's symbol name says it ('CONN SIM CARD', 'MICRO SD CARD CONN', 'Micro_SD_Card')
CARD_KINDS = (("microsd", r"MICRO[ _-]?SD|(?<![A-Z])[UΜµ]SD|(?<![A-Z])T(?:RANS)?[ _-]?FLASH|(?<![A-Z])TF(?![A-Z])"),
              ("sim", r"SIM(?=[ _-]?CARD|[ _-]?SOCKET|[ _-]?HOLDER|[ _-]?CONN|[^A-Z]|$)"),
              ("sd", r"(?<!MICRO)(?<!MICRO[ _-])(?<![A-Z])(?:MINI[ _-]?)?SD(?:HC|XC|IO)?(?=[ _-]?CARD|[^A-Z]|$)|SECURE DIGITAL"))


def other_card(desc, symbol):
    """Is the KiCad symbol's card one the listing does not name? A listing that names another card (SIM, SD, a memory
    stick), or none at all ('CARD CONNECTOR 8POS'), gets no card symbol; with no listing the land and its pads decide."""
    says, draws = ({k for k, rx in CARD_KINDS if re.search("(?i)" + rx, str(t or ""))} for t in (desc, symbol))
    return bool(str(desc or "").strip()) and not says & draws


def land_symbol_names(land, names):
    """The KiCad symbols named like one of KiCad's lands: those that are, or start with, the land name's leading
    words, the most words that name any ('USB_C_Receptacle' of USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_
    Horizontal: USB_C_Receptacle, USB_C_Receptacle_USB2.0_16P ...). At least two words; [] when none."""
    toks = str(land or "").split("_")
    for k in range(len(toks), 1, -1):
        stem = "_".join(toks[:k])
        hit = sorted(n for n in names if n == stem or n.startswith(stem + "_"))
        if hit:
            return hit
    return []


def land_symbol_fits(filters, pins, pads, land_ref):
    """A KiCad symbol is the one drawn for a KiCad land: its footprint filter names the land and its pin numbers are
    exactly the land's pads."""
    from .resolve import _filter_hit
    return bool(pins) and set(pins) == set(pads) and _filter_hit(filters, land_ref)


# An ALLOW-list (2026-12-09, review C finding 3): the part search's description must itself call the part a plain
# strip of numbered contacts: a header, a socket strip, a terminal block, an FFC / FPC connector, a wire-to-board
# housing, a DIP / SIP socket, or a receptacle / socket / plug strip of so many positions at a pitch. A receptacle, socket
# or plug with no pitch ('CONN RCPT 19POS SMD R/A': an HDMI socket listed without its name) is not one.
PLAIN_WORDS = (r"\bHEADERS?\b", r"\bHDR\b", r"\bHOUSINGS?\b", r"\bHSG\b", r"WIRE[ -]TO[ -]BOARD", r"TERMINAL BLOCKS?",
               r"\bTERM BLK\b", r"\bFFC\b", r"\bFPC\b", r"SOCKET STRIPS?", r"\b[DS]IP SOCKETS?\b", r"\bSOCKETS? [DS]IP\b",
               r"\b(?:RCPT|RECEPTACLES?|SOCKETS?|SKT|PLUG)\b(?=.*\b\d+\s?POS\b)"
               r"(?=.*(?:(?<![\w.])0?\.\d{1,3}(?![\w.])|\b\d+(?:\.\d+)?\s?MM\b))")
PLAIN_CONNECTOR = re.compile("(?i)" + "|".join(PLAIN_WORDS))
# ... and never a part whose contacts have roles the symbol would have to name: a contact family with named signals
# (USB in any spelling, Type-C, jacks, RJ / modular, audio and phone, power and DC, coax families and their impedance,
# card / SIM / memory sockets, HDMI, D-Sub ...), a polarised or powered part, a switch, relay or other component.
NAMED_WORDS = (r"USB", r"TYPE[ -]?C\b", r"\bTYP C\b", r"JACK", r"\bRJ\d*", r"MODULAR", r"ETHERNET", r"PHONE", r"AUDIO",
               r"STEREO", r"\bDC\b", r"POWER", r"\bPWR\b", r"BARREL", r"\bXT\d{2}\b", r"ANDERSON", r"COAX", r"\bRF\b",
               r"\bSMA\b", r"\bSMB\b", r"\bSMP\b", r"\bM?MCX\b", r"\bBNC\b", r"\bTNC\b", r"U\.FL", r"W\.FL", r"\bMHF",
               r"\bUMCC?\b", r"IPEX", r"\d+\s?OHM", r"ANTENNA", r"CARD", r"\bSIM\b", r"DIMM", r"MEMORY", r"\bSD\b",
               r"MICRO ?SD", r"TRANSFLASH", r"COMPACT ?FLASH", r"HDMI", r"DISPLAY ?PORT", r"\bDVI\b", r"THUNDERBOLT",
               r"FIREWIRE|IEEE ?1394", r"SATA", r"\bPCIE?\b", r"\bM\.2\b", r"\bDIN\b(?! ?RAIL)", r"\bXLR\b", r"\bMIDI\b",
               r"SPEAKON", r"\bD-?SUB\b", r"\bD[A-E]-?\d{1,2}\b", r"QWIIC", r"STEMMA", r"\bFAN\b", r"\bCAM(?:ERA)?\b",
               r"\bLGA", r"\bBGA", r"\bPGA", r"PLCC", r"\bCPU\b", r"BATT", r"\bCELL\b", r"\bCOIN\b", r"\bCR\d{4}\b",
               r"SWITCH", r"RELAY", r"\bLEDS?\b", r"DIODE", r"FUSE", r"BUZZER", r"TRANSDUCER", r"SPEAKER", r"MOTOR",
               r"CRYSTAL", r"OSCILLATOR", r"TRANSIST", r"MOSFET", r"SENSOR", r"\bIC\b(?!\s+[DS]IP\s+SOCKET)",
               r"REGULATOR", r"INDUCTOR", r"CAPACITOR", r"RESISTOR", r"POTENTIOMETER", r"TRIMMER", r"POLARI[SZ]ED",
               r"\bLAMP\b")
NAMED_CONTACTS = re.compile("(?i)" + "|".join(NAMED_WORDS))
_UNIT_WORDS = {"A", "V", "W", "MA", "MV", "MM", "CM", "IN", "N", "G", "KG", "PCS", "OHM", "MOHM", "%"}
# a contact's name as a pin table prints it: capitals ('VBUS', 'GND', 'D-', 'CC1', 'SHIELD'), or a word with a digit or a
# sign ('Data+', 'Vcc1'); not a word of a sentence or an address ('End', 'Pins', 'Str.', 'max.')
CONTACT_NAME = re.compile(r"(?=.*[A-Za-z])[A-Z0-9+\-_/#~()]+|[A-Za-z]+\d+[A-Za-z0-9]*[+\-]?|[A-Za-z]+[+\-]")


# The plain connector's numbers-only symbol (numbered_only, Run.plain_symbol) is NOT released for now (second review,
# 2026-12-09): table_names_contacts sees one table form only ('1 VBUS', 'VBUS 1' in capitals), so the symbol stood
# beside PDFs that name the contacts in other forms (lower or mixed case, words such as 'Power' / 'Ground', 'Pin 1
# VBUS', '1: VBUS', '1. VBUS', '1VBUS', two contacts per line, numbers counting down, numbers in one line and names in
# the next, circled numbers), and the description's deny-list misses contact families listed without their family
# word. Run.put_datasheet passes no plain reason while this is False. Turn it on only with a contact-table reader that
# refuses on every such form (the second review's twenty forms, review2/C/b12_plain_gate.py) and a description test
# that needs no family word.
# It does count when the second read, asked for every pin's printed name, found none either (crosscheck.names_none,
# 2026-12-22): two reads of the pages see the names in any of those forms, which the text pattern does not.
PLAIN_SYMBOL_RELEASE = False


def table_names_contacts(texts, nums):
    """The PDF's text layer prints a table that names this connector's contacts (texts: {page: text}; nums: the
    contact numbers) -> the first page of it, or None. A table's rows: one after another, each a contact number and a
    name for it (digits in it too: '5 CC1', 'DAT0 7'), number first ('1 VBUS Power', or one number per package before
    it: '1 3 VBUS') or the name alone before it ('VBUS 1'), the numbers going up one by one
    with two names at least ('1 VBUS', '2 D-'; not a drawing's '4 PLACES', '3 PLACES' or 'FIG 1' ... 'FIG 2'); such
    rows over the whole PDF must name two contacts at least and at least half of them. A numbers-only symbol is then
    poorer than the datasheet (numbered_only refuses). A contact number is ASCII digits: a circled or raised digit
    (U+2776 before 'Series name' on Hirose's sheets) passes str.isdigit() and int() refuses it (second review
    2026-12-09)."""
    from . import pin_text as PT
    want, named, first = {str(n) for n in nums}, set(), None
    for page, text in sorted((texts or {}).items()):
        run = []                                                  # [(number, name)] of the rows one after another
        for cells, _ in PT._rows(str(text or "")) + [(None, None)]:
            row, lead = None, 0
            while cells is not None and lead < len(cells) and cells[lead].isascii() and cells[lead].isdigit():
                lead += 1                                         # the leading number cells ('1', or '1 3' per package)
            if cells is not None and 0 < lead < len(cells):
                row = (str(int(cells[0])), cells[lead])           # '1 VBUS Power', '01 VBUS', '1 3 VBUS', '5 CC1'
            elif cells is not None and lead == 0 and len(cells) > 1 and cells[1].isascii() and cells[1].isdigit():
                row = (str(int(cells[1])), cells[0])              # 'VBUS 1', 'CC1 5'
            if row and not (row[0] in want and PT._NAME.match(row[1]) and CONTACT_NAME.fullmatch(row[1])
                            and row[1].upper() not in _UNIT_WORDS):
                row = None
            if row and run and row[0].isdigit() and run[-1][0].isdigit() and int(row[0]) == int(run[-1][0]) + 1:
                run.append(row)
                continue
            if len(run) >= 2 and len({nm.upper() for _, nm in run}) >= 2:
                named |= {n for n, _ in run}
                first = first or page
            run = [row] if row else []
    return first if len(named) >= max(2, (len(want) + 1) // 2) else None


def numbered_only(pins, pads, desc, folder, land_src="", texts=None):
    """A datasheet read's symbol that names every pin only by its own number, for a plain connector, says nothing a
    datasheet could contradict: when its pin numbers are exactly the numbered pads of the part's land, its symbol half
    is confirmed once the footprint half is (S5 NUMONLY, 2026-12-09). It lets through a symbol poorer than the
    datasheet (no contact functions), never a wrong one -> the reason, or None. pins: [(number, name)]; pads: the
    land's pad numbers (pad_numbers); desc: the part search's description; folder: the plan folder; land_src: the
    footprint's source ('kicad:Lib:Name', 'datasheet:...'); texts: the part's PDF's text layer, {page: text}. Refused
    unless every one holds:
      - every pin's name is its own number (or blank), no number twice;
      - the land's numbered pads are exactly those numbers, and its other pads are mounting pads ('MP') only;
      - the part is a plain connector: the plan's Connectors folder (the BOM line's designator / category), the part
        search's description calls it a plain strip of numbered contacts (PLAIN_CONNECTOR, an allow-list) and names
        no contact family with named signals and no part with roles (NAMED_CONTACTS: USB, Type-C, a jack, RJ45, a
        coax or card socket, a battery holder, a switch ...), and a KiCad land is in a Connector / TerminalBlock
        library;
      - the PDF has a text layer, and it prints no table that names the contacts (table_names_contacts): a scan
        cannot show that it names none."""
    nums = [str(n or "").strip() for n, _ in pins or ()]
    if not nums or len(set(nums)) != len(nums) or not all(nums):
        return None
    from .crosscheck import numbered                  # ('1', 'Pin_1', 'P1' for pin 1)
    if any(str(nm or "").strip() not in ("", "~") and not numbered(n, nm) for n, (_, nm) in zip(nums, pins)):
        return None                                   # a pin named by function: for the pin table to check
    pads = {str(p) for p in pads or ()}
    if {p for p in pads if p != "MP"} != set(nums):
        return None
    if len(nums) == 1:                                # one terminal: no other pin to take it for (a test point)
        return "the part has one terminal, and the land has that one pad"
    if not str(folder or "").rstrip("/").endswith("Connectors") or not PLAIN_CONNECTOR.search(str(desc or "")) or \
            NAMED_CONTACTS.search(str(desc or "")):
        return None
    src = str(land_src or "").split(":")
    if src[0] == "kicad" and not (len(src) == 3 and src[1].startswith(("Connector", "TerminalBlock"))):
        return None
    if src[0] not in ("kicad", "datasheet"):
        return None
    if not any(str(t or "").strip() for t in (texts or {}).values()) or table_names_contacts(texts, nums):
        return None
    return (f"the symbol names each of its {len(nums)} pins only by its own number, and those are exactly the land's "
            "numbered pads: a plain connector's symbol, which claims nothing the datasheet could contradict")


def resolve_standard(texts, case, device, kind, mpn, desc, **line):
    """stdparts.resolve for a part's own texts and its part search's case. Where they name no land (DigiKey's group
    'TO-236-3, SC-59, SOT-23-3' read name by name ends at KiCad's ambiguous 'SOT-23-3'; '44-TQFP' names no body), the
    one land the case and its device package name together (case_or_device_land) is the part's."""
    from . import stdparts as SP
    res = SP.resolve(list(texts) + [case], kind, mpn, desc, **line)      # line: value, maker, search (stdparts.resolve)
    if res["footprint"] or not case or kind == "CP" or "disagree" in str(res.get("fp_how") or ""):
        return res                                    # (a case whose own size codes disagree, '0402 (1006 Metric)',
    land = case_or_device_land(case, device, kind)    # names no land by any reading: held as before)
    if land and land == SP.dip_case(case):            # a DIP is built from its case only when everything the search
        plain, why = SP.dip_plain(case, device, kind, " ".join(str(x or "") for x in (desc, line.get("search"))))
        if not plain:                                 # says of the part is the plain moulded DIP (stdparts.dip_plain)
            return dict(res, fp_how=f"the part search's case {case!r} names {land}, not built: {why}")
    if land:
        named = SP.resolve(list(texts) + [land], kind, mpn, desc, **line)
        if named["footprint"] == land:
            named["fp_how"] = f"the part search's case {case!r}" + (f" and device package {device!r}" if device else "") \
                + f" name {land}"
            return named
    return res


LAND_SHAPE = re.compile(r"(?:[A-Z][A-Za-z]+_(?:[A-Z]{2,4}_)?)?([A-Z]+)-(\d+)W?(-1EP)?_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm"
                        r"_P(\d+(?:\.\d+)?)mm(?:_EP\d+(?:\.\d+)?x\d+(?:\.\d+)?mm)?(?:_ThermalVias)?(?:_TopTented)?")
CASE_SHAPE = re.compile(r'(\d+)-([A-Za-z]+)(?:, (\d+)-([A-Za-z]+))?(?: \(0?\.\d+", (\d+(?:\.\d+)?)mm Width\))?(,? Exposed Pad)?')
DEVICE_BODY = re.compile(r"(\d+)-([A-Za-z]+) \((\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)\)")
LEADED, LEADLESS = ("SOIC", "SSOP", "TSSOP", "QSOP"), ("QFN", "DFN")


# an SO-8 sized power package with a drain pad under it (PowerPAK SO-8, SO-8FL, LFPAK, Power-SO8, an exposed pad):
# never the plain SOIC-8 land
POWER_SO8 = re.compile(r"(?i)power\s*-?\s*(?:pak|so|di)|\bSO-?8\s*-?\s*FL\b|LFPAK|\bPG-TDSON|\bTDSON|"
                       r"exposed|\bE?PAD\b|\bEP\b|thermal\s+pad|\bSO-?8\s*-?\s*EP\b")


def package_family(word):
    """A package word as its land family: a distributor's height and pitch letters on a leadless package are not
    another land (VFQFN, WQFN, XFDFN: QFN / DFN), SO / SOP is SOIC, and the 3 mm TSSOP group's names are one family
    (TFSOP, MSOP, VSSOP: told apart from the 4.4 mm TSSOP by the width, which is always compared too)."""
    w = re.sub(r"^[VWUXTLH]{0,2}F?(?=(?:QFN|DFN)$)", "", str(word or "").upper())
    return {"SO": "SOIC", "SOP": "SOIC", "TFSOP": "TSSOP", "MSOP": "TSSOP", "VSSOP": "TSSOP"}.get(w, w)


def case_fits_land(case, device, land, names):
    """Is a part search's case the package of this KiCad land, although it does not name the land alone? The same
    family (package_family), pin count and exposed pad, and the same body: the case's width for a leaded package
    ('8-SOIC (0.209", 5.30mm Width)' and SOIC-8_5.3x5.3mm), the device package's body for a leadless one ('24-QFN
    (4x4)' and QFN-24-1EP_4x4mm), which the case does not give. And no KiCad land (names) of that family, count, pad
    and body has another pitch ('20-TSSOP 4.40mm' is KiCad's 0.5 and 0.65 mm land: not told apart). What stays open
    (a leaded body's length, the exposed pad's size) is then the choice of KiCad's symbol for this part. Any other
    wording of the case ('Dual Rows', a lead count, a group of other names) or of the land's name: False."""
    m, c = LAND_SHAPE.fullmatch(str(land or "")), CASE_SHAPE.fullmatch(str(case or "").strip())
    if not m or not c or (c.group(3) and c.group(3) != c.group(1)):
        return False
    fam, pins, pad, pitch = package_family(m.group(1)), int(m.group(2)), bool(m.group(3)), float(m.group(6))
    x, y = float(m.group(4)), float(m.group(5))
    if int(c.group(1)) != pins or bool(c.group(6)) != pad or fam not in {package_family(w) for w in (c.group(2), c.group(4)) if w}:
        return False
    if fam in LEADED and c.group(5):
        def body(mm):
            return abs(float(mm.group(4)) - float(c.group(5))) <= 0.06
    elif fam in LEADLESS and not c.group(5):
        d = DEVICE_BODY.fullmatch(str(device or "").strip())
        if not d or int(d.group(1)) != pins or package_family(d.group(2)) != fam:
            return False
        size = sorted((float(d.group(3)), float(d.group(4))))

        def body(mm):
            return all(abs(a - b) <= 0.06 for a, b in zip(sorted((float(mm.group(4)), float(mm.group(5)))), size))
    else:
        return False
    if not body(m):
        return False
    for n in names:
        o = LAND_SHAPE.fullmatch(str(n))
        if o and package_family(o.group(1)) == fam and int(o.group(2)) == pins and bool(o.group(3)) == pad and body(o) \
                and abs(float(o.group(6)) - pitch) > 0.005:
            return False
    return True


# JEDEC's registered outline -> the package's common name, for the two a distributor files under the outline alone
JEDEC_OUTLINE = {"253": "SOT-143", "261": "SOT-223"}


def jedec_case_fits(case, device, land):
    """Is a part search's case, written as a JEDEC outline alone ('TO-253-4, TO-253AA': SOT-143; 'TO-261-4, TO-261AA':
    SOT-223), the package of this KiCad land? Every name of the case is one outline (its four terminals or its AA
    variation), the device package, when given, is that package's common name ('SOT-143-4', 'SOT-223-3': not the
    mirrored SOT-143R), and the land is KiCad's land of that name: SOT-143, SOT-223 or SOT-223-3_TabPinN (how the
    tab is numbered is the choice of the KiCad symbol whose land it is). Anything else: False."""
    words = [w for w in re.split(r"\s*,\s*", str(case or "").strip()) if w]
    hits = [re.fullmatch(r"(?i)TO-?(253|261)(?:-4|AA)?", w) for w in words]
    if not words or not all(hits) or len({h.group(1) for h in hits}) != 1:
        return False
    name = JEDEC_OUTLINE[hits[0].group(1)]
    if str(device or "").strip() and not re.fullmatch(re.escape(name) + r"(?:-[34])?", str(device).strip(), re.I):
        return False
    return bool(re.fullmatch(re.escape(name) + (r"(?:-3_TabPin\d)?" if name == "SOT-223" else ""), str(land or "")))


# a leaded package with a pad under its body, by the name alone (8-HTSSOP, 8-HVSSOP, 8-HSOIC, 8-PowerTSSOP): never a
# table land that has no exposed pad (stdparts.EP_WORD has the other wordings: '-EP', 'PowerPAD', 'Exposed Pad')
H_FORM = re.compile(r"(?i)(?<![A-Z])(?:H[TV]?SSOP|HSOIC|HSOP|HMSOP|HTQFP|HLQFP|POWER\s*-?\s*T?SSOP|ESOP|ESOIC|E[TM]?SSOP|EMSOP)(?![A-Z])")
# ... the wordings plain enough for a sentence (a description's 'PP' is a film, its 'EP13' a core)
PAD_SAID = re.compile(rf"(?i)(?:exposed|thermal)[\s_-]*pad|PowerPAD|-\d?EP(?![A-Z0-9])|{H_FORM.pattern[4:]}")
# ... and the words that say it has none: 'SOIC-8 without exposed pad', 'SOIC-8 (no EP)', 'non-EP'
NO_PAD = re.compile(r"(?i)(?<![A-Z])(?:without|w/o|no|non)[\s-]+(?:an?\s+|the\s+)?(?:(?:exposed|thermal)[\s_-]*pad|E[\s_-]?PAD|EP|PowerPAD)(?![A-Z])")


def names_other_package(text, land):
    """The words of a part search's package text (its device package beside a case that names the table land `land`,
    or its case beside a device package that does) that make the part another package than `land` -> those words,
    else None (stdtable review 2026-12-09: '8-TSSOP (0.173", 4.40mm Width)' + '8-HTSSOP' gave the TSSOP land, no
    pad under the body; 'TO-263-4, D2PAK (3 Leads + Tab)' + 'SOT-89-3' the SOT-89 land):
    - a pad under the body (stdparts.EP_WORD, an H- or Power form: 8-HTSSOP, PowerPAD-8) on a land with none;
    - a lead count written first ('14-TSSOP') that is not the land's (stdparts._counts_ok: one more on a land with a
      tab or pad);
    - the family of a leaded or leadless land written first, another ('8-SOIC' beside a TSSOP land; SO, SOP and SOIC
      are one family, MSOP, VSSOP and TSSOP one, and LQFP and TQFP one here: the same land at another height);
    - a package name the tables know as another land ('D2PAK', 'TO-263-3', 'SOT-223' beside a SOT-89 land); one of
      the same outline ('SOT-23-3' and SOT-23, 'D2PAK' and TO-263-4) or one they do not know ('SOT-5') says nothing.
    A text that lists the land by name ('LFPAK56, Power-SO8') names it."""
    from . import stdparts as SP
    t, e = str(text or ""), SP.packages().get(land) or {}
    if not t.strip() or not land or any(SP._norm(w) == SP._norm(land) for w in re.split(r"\s*,\s*", t)):
        return None
    ep = (SP.EP_WORD.search(t) or H_FORM.search(t)) if not e.get("exposed_pad") else None
    if ep:
        return ep.group(0).strip()
    first = re.match(r"\s*(\d{1,3})\s*-\s*([A-Za-z]+)", t)
    if first and SP._counts_ok(land) and int(first.group(1)) not in SP._counts_ok(land):
        return first.group(0).strip()
    shape = LAND_SHAPE.fullmatch(land)
    family = lambda w: {"LQFP": "TQFP"}.get(package_family(w), package_family(w))   # noqa: E731
    if first and shape and family(first.group(2)) in LEADED + LEADLESS + ("TQFP",) \
            and family(first.group(2)) != family(shape.group(1)):
        return first.group(0).strip()

    def outlines(name):                               # a land's own outline names: SOT-23-5 -> SOT23, SOT235
        out = {k for k, v in list(SP.ALIASES.items()) + list(SP.DIODE_ALIASES.items()) if v == name}
        for m in SP.PKG_WORD.finditer(name):
            out |= {SP._norm(m.group(0)), SP._norm(re.sub(r"(?<=\d)-\d+$", "", m.group(0)))}
        return out
    mine = outlines(land)
    for m in SP.PKG_WORD.finditer(t):
        for key in dict.fromkeys((SP._norm(m.group(0)), SP._norm(re.sub(r"(?<=\d)-\d+$", "", m.group(0))))):
            if key not in SP.ALIASES and key not in SP.DIODE_ALIASES and key not in SP.AMBIGUOUS:
                continue                              # a name the tables do not know: says nothing
            other = SP.ALIASES.get(key) or SP.DIODE_ALIASES.get(key)
            if key not in mine and not (other and (other == land or outlines(other) & mine)):
                return m.group(0)
            break
    return None


def case_or_device_land(case, device, kind=None):
    """The land a part search's case names, settled by its device package where the case alone names none: DigiKey's
    'Package / Case' '32-TQFP' fits several bodies, its 'Supplier Device Package' '32-TQFP (7x7)' one. The device
    package is used only when the case names no land, or when the case is a group that lists the device package's land
    by name ('SOT-23-6 Thin, TSOT-23-6' + 'TSOT-23-6'); a device package naming another land than the case: None. A
    case and a device package that name two packages (names_other_package: '8-TSSOP (0.173", 4.40mm Width)' +
    '8-HTSSOP', 'TO-263-4, D2PAK (3 Leads + Tab)' + 'SOT-89-3') name none either; nor does a listing whose words say the
    leads are formed or the body is a long one (stdparts.other_form, audit REL-13): that is not the plain land."""
    from . import stdparts as SP
    if SP.other_form(case) or SP.other_form(device):
        return None
    if SP.tsop2_land(case, device):                   # '44-TSOP (0.400", 10.16mm Width)' + '44-TSOP II': the case gives
        return SP.tsop2_land(case, device)            # the count and width, the device package the type (both needed)
    n = case_land(case, kind)
    if re.fullmatch(r"(?i)\s*T?SOT-?23[- ]THIN\s*", str(device or "")):   # 'SOT-23-THIN': the thin body with no lead
        device = ""                                                        # count, not the three-lead SOT-23
    d = case_land(device, kind) if str(device or "").strip() else None
    if d and SP.leads_tab_clash(case, d):             # the case counts five leads beside the tab, the device package
        return None                                   # says only 'D2PAK' (the two-lead land): not that land
    if n and d != n and str(device or "").strip() and (SP.POWER_PKG.search(n) or SP.POWER_PKG.search(str(device))) \
            and not any(SP._norm(w) == SP._norm(n) or SP.ALIASES.get(SP._norm(w)) == n
                        for w in re.split(r"\s*,\s*", str(device))):
        return None                                   # a power package (the case's land: LFPAK56 from 'SC-100, SOT-669';
    #                                                   or the device package's word: 'PowerSO-8' beside an 8-SOIC case):
    #                                                   the device package, where given, must list the case's land
    #                                                   ('LFPAK56, Power-SO8'; not 'LFPAK', 'LFPAK56E', '8-SO')
    if n == "SOT-23" and not d and SP.names_only(device, "SOT-23") == (True, False):
        return None                                   # the group 'TO-236-3, SC-59, SOT-23-3' and a device package
    #                                                   'SC-59': this part is the SC-59 body, not SOT-23's
    if n and not d and names_other_package(device, n):
        return None                                   # the device package names another package ('8-HTSSOP')
    if not d or d == n:
        return n
    if n is None:                                     # the case's own words name another package than the device's
        return None if names_other_package(case, d) else d    # land ('TO-263-4, D2PAK (3 Leads + Tab)' + 'SOT-89-3')
    return d if SP._norm(d) in {SP._norm(w) for w in re.split(r"\s*,\s*", str(case))} else None


def case_land(case, kind=None):
    """The one standard-table land a part search's case text names -> table name or None: '8-SOIC (0.154", 3.90mm
    Width)' -> SOIC-8_3.9x4.9mm_P1.27mm; DigiKey's group 'TO-236-3, SC-59, SOT-23-3' -> SOT-23 (stdparts.names_only:
    every name it lists that the tables know is that land). Two lands, or none: None."""
    from . import stdparts as SP
    if not str(case or "").strip():
        return None
    if SP.dip_case(case):                                        # '28-DIP (0.300", 7.62mm)': KiCad's DIP-28_W7.62mm (a
        return SP.dip_case(case)                                 # DIP's land is its pin count and row spacing)
    for k in dict.fromkeys((kind, "D")):
        try:
            n = SP.footprint_for([case], kind=k)[0]
        except Exception:
            n = None
        if n:
            break
    else:
        lands = {v for v in SP.ALIASES.values() if v} | {v for v in SP.DIODE_ALIASES.values() if v}
        hits = [l for l in sorted(lands) if SP.names_only(case, l, group=True) == (True, True)]
        n = hits[0] if len(hits) == 1 else None
        if n and SP.count_first_clash(case, n):                  # '8-SOT-23': eight leads, not the three-lead SOT-23
            n = None
    if n and re.search(r"(?i)TO-?236", str(case)) and n != "SOT-23":       # TO-236 is SOT-23's JEDEC name: a text
        return None                                                        # naming it and another land names two
    if n and SP.leads_tab_clash(case, n):                                  # 'D2PAK (5 Leads + Tab)': not the two-lead
        return None                                                        # TO-263-2 its family word names
    return n


# a datasheet read with one of these review items stays with a person whatever agrees: the PDF may not be this part's,
# its package drawing came from elsewhere, or the read had to set a difference aside
UNSURE_READ = re.compile(r"does not seem to name|datasheet from your folder|not downloaded here|found by a web search|"
                         r"package drawing came from|no drawing of this package|instruction-like text|"
                         r"set aside|check it is this part", re.I)
# ...of which these say the PDF read may be another part's, or not what it seems: a person's to confirm, never the opt-in
# AI hold reviewer's (review 2026-11-25, r1 F2)
NOT_THIS_PART = re.compile(r"does not seem to name|found by a web search|package drawing came from|"
                           r"no drawing of this package|instruction-like text|set aside|check it is this part", re.I)
# ...and the pins that came from the maker's pin-out file (datasheet.Reader._pinout_pins): checked against the file
PINOUT_FILE = re.compile(r"^the pins came from the maker's pin-out file ")
# ...except the one difference set aside that leaves no doubt about the part: a two-terminal read built from the maker's
# whole land, called chip on one side and molded on the other, with its pin count and body agreed (crosscheck._label_only),
# or its body measured with and without the metal ends, with its pads, pin count and width agreed (crosscheck._body_ends);
# or a power package's tab counted as a pin on one side only, with everything else agreed and the land a checked table's
# that the drawing's leads, tab and body name on their own (crosscheck._settle_tab, stdparts.identify_tab)
TAB_COUNT = (r"(?:(?:pin count \d vs \d|exposed pad none vs yes): only how the tab is counted differs, and the read "
             r"names the checked tab land [\w.-]+ \([^;()]*\), so the footprint is built from it|pin count read \d, second read "
             r"\d: the second read left the tab \(pin \d\) out of its count, and both reads list the same pin numbers, the "
             r"tab's included)")
WORD_ONLY = re.compile(r"cross-check agreed once a difference was set aside: (?:" + TAB_COUNT + r"|(?:package type read "
                       r"(?:chip|molded), other source (?:chip|molded): a word only|body length read [\d.]+ mm, other source "
                       r"[\d.]+ mm: with and without the metal ends), the pads are built from the maker's land); "
                       r"check it on the drawing")


# A review line the reader coded (ecadlib.holds) is sorted by its code whatever its words say; an uncoded one (read
# back from a file) by its words, as above. A code only adds: the words still count too.
def unsure_read(line):
    """The line says the PDF or its drawing may not be this part's (UNSURE_READ)."""
    return HL.code_of(line) in HL.UNSURE or bool(UNSURE_READ.search(str(line)))


def not_this_part(line):
    """...and a person, not the AI hold reviewer, confirms it (NOT_THIS_PART)."""
    return HL.code_of(line) in HL.THIS_PART or bool(NOT_THIS_PART.search(str(line)))


ASSISTANT_PDFS = "your assistant's pdfs folder"        # where own_pdf says a PDF put_datasheet saved came from


def pinout_file(line):
    """The pins came from the maker's pin-out file (PINOUT_FILE)."""
    return HL.code_of(line) in HL.PINOUT or bool(PINOUT_FILE.match(str(line)))


def description_package(item, ln, fp_name):
    """The BOM description's words that name the package ("LQFP-64", "VQFN-32 (RHB)", "SO-8 PowerPAD (DDA)"), when the
    footprint name names none -> text or ''. One comma-separated phrase of the description, as written."""
    from . import ds_route as DR
    if DR.package_tokens(str(fp_name or "")):
        return ""
    for d in dict.fromkeys(str(x) for x in (item.get("description"), (ln or {}).get("description")) if x):
        for seg in re.split(r"[,;]", d):
            if DR.package_tokens(seg) and len(seg.strip()) <= 60:
                return seg.strip()
    return ""


POLAR_GENERIC = re.compile(r"(?i)(?:^|:)(?:C_Polarized\w*|CP(?:_Small)?\w*|D|D_Small|LED\w*)$")


def polarity_unmarked(symbol, res, got, pins=None):
    """Why a footprint built from a read may not go out under a polarized symbol the read did not draw (KiCad's
    Device:C_Polarized, CP, D, LED: + or the cathode on pin 1; or any whose pins {number: name} name both ends), or
    None. The read numbers the pads and says whether a mark is drawn (its "polarized" word; the mark is always at pad
    1: footprint_gen), the symbol says which pin is which: nothing else compares the two.
    2026-12-06, D1: no mark, and the part could be placed either way round (the PDF's land table that confirms the
    Panasonic cans' lands says nothing about polarity). 2026-12-22, REL-7: a sheet that numbers the anode 1 under
    KiCad's LED symbol (pin 1 the cathode) went out with anode and cathode swapped, both reads agreeing on it."""
    from . import footprint_rules as FR
    if not got or not any(g == "footprint" for g in got) or "symbol" in got:
        return None
    src = str((symbol or {}).get("source") or "") if isinstance(symbol, dict) else ""
    name = src.split(":")[-1]
    drawn = FR.positive_pin(pins or {})
    if drawn:
        plus = drawn[0] if drawn[1] != "letter" else None
    else:                                             # (KiCad's C_Polarized names no pin: + is pin 1)
        plus = POLAR_GENERIC.search(src.split(":", 1)[-1] if src.startswith("kicad:") else src) and \
            ("1" if name.upper().startswith("C") else "2")
    if not plus:
        return None
    res = res or {}
    if (res.get("spec") or {}).get("polarized") is not True:
        return (f"the symbol ({name}) is polarized but the land built from the read draws no polarity mark "
                "(the read did not say the part is polarized)")
    read = FR.positive_pin({str(q.get("num")): q.get("name") for q in (res.get("symbol") or {}).get("pins") or ()})
    if not read:
        return (f"the symbol ({name}) is polarized but the read does not name which pad is the "
                f"{'+' if name.upper().startswith('C') else 'cathode'}, so the land's pad numbers are not compared with "
                "the symbol's pins")
    if read[0] != plus:
        return (f"the symbol ({name}) has its anode / + on pin {plus} but the datasheet read has it on pad {read[0]}: the "
                "part would be placed backwards")
    return None


def table_doubt(res):
    """The read's line that most of its numbers are not its PDF's dimension table's (holds.TABLE_OFF), or None. A second
    read of the same page can repeat the misread, so it does not settle the line; a source that is no read does: the
    checked standard table the BOM or the part search names, KiCad's land, the land drawing's printed numbers."""
    if any(c.get("status") == "agreed" and c.get("source") in ("standard table", "kicad land", "pdf land text")
           and not CC._self(c) for c in ((res or {}).get("cross_check") or {}).get("checks") or ()):
        return None
    return next((str(r) for r in (res or {}).get("needs_review") or () if HL.TABLE_OFF in str(r)), None)


_BELOW = r"(?:bottom|btm|below|under(?:side|neath)?|back(?:side)?|rear|reverse|(?:solder(?:ing)?|terminals?|electrodes?)[\s-]*side)"
BOTTOM_VIEW = re.compile(rf"(?i)\b{_BELOW}[\s-]*(?:side[\s-]*)?views?\b|\bview(?:ed)?\b[\s:-]*(?:from|of|on)?\s*(?:the\s*)?{_BELOW}\b|"
                         r"\b(?:seen|looking|as seen)\s+(?:up\s+)?(?:from|at)\s+(?:the\s+)?" + _BELOW + r"\b")


def mirror_doubt(res, job):
    """Why a pad table copied from a datasheet may be the land seen from below, or None. Many sheets print the pad
    numbers on the outline's bottom view and draw the land without any, and two reads that copy them from there agree
    on a mirrored land (audit REL-18). A row of leads and one big pad has a direction of its own
    (footprint_check.row_and_tab_turn): clockwise is refused. A land whose direction no rule can tell (a connector's
    one row, a zig-zag) is refused only when its mirror image is another land and the PDF prints a bottom view. Not
    asked: a through-hole land (it waits for a person), a land KiCad's own land for the series confirmed."""
    from . import footprint_check as FC, pin_text as PT
    spec = (res or {}).get("spec") or {}
    if not spec.get("pad_table") or any(c.get("source") == "kicad land" and c.get("status") == "agreed"
                                        for c in (res.get("cross_check") or {}).get("checks") or ()):
        return None
    pads = CC.pad_layout(spec)
    if not pads:
        return None
    try:
        text, same = F.build(spec)[0], spec.get("same_net") or ()
        turn = FC.row_and_tab_turn(text, same)
        if turn is False:
            return ("its leads and its big pad are numbered clockwise seen from the top: the numbers may be the bottom "
                    "view's (compare pad 1's place with the drawing's top view)")
        if turn or CC.pads_alike(pads, [(n, -x, y, w, h) for n, x, y, w, h in pads])[0]:
            return None                               # the right way round, or the same land seen from below
        table = dict(spec["pad_table"], view="top" if spec["pad_table"].get("view") == "bottom" else "bottom")
        other = F.build(dict(spec, pad_table=table))[0]
        if any(FC.CLOCKWISE in m for _, _, m in FC.check(other)) or FC.row_and_tab_turn(other, same) is not None:
            return None                               # the numbering rule reads this land, and passed it as it is
        texts = PT.page_texts(job.get("data")) if job.get("data") else {}
        seen = [p for p, t in sorted(texts.items()) if BOTTOM_VIEW.search(str(t or ""))]
        if job.get("data") and not any(str(t or "").strip() for t in texts.values()):
            return ("the PDF has no text to tell whether its drawing is a bottom view (a mirrored land): compare pad 1's "
                    "place with the drawing's top view")
    except Exception as e:                            # noqa: BLE001 -- a check that breaks releases nothing
        return f"the check for a mirrored land could not run ({type(e).__name__})"
    return (f"PDF page {seen[0]} prints a bottom view, and nothing in the pad numbers tells whether the land was read "
            "from it (a mirrored land): compare pad 1's place with the drawing's top view") if seen else None


# a release on your assistant's own two agreeing reads (Oliver 2026-12-12: "yes they can skip i think but flag it but
# pass it"): what read_confirmed says, and the flag the part carries so a person can look at it later
AGREEING = "your assistant's own second read"
AGREEING_FLAG = ("released on two agreeing reads by your assistant, not checked by a person: compare it with the "
                 "datasheet when you can ([datasheet] agreeing_reads = \"hold\" waits for your look instead)")


def package_texts(land, case, device):
    """The words that say which package a part comes in, for the pin table's column (pin_text._named_column): the
    land's name, the part search's case and its device package. A case is often a group ('8-TSSOP, 8-MSOP' for TI's
    VSSOP): with no land or no device package beside it, a case that names several families says nothing, or the
    TSSOP column of a sheet headed 'VSSOP TSSOP' passed for this part's (review 2026-12-21)."""
    from . import pin_text as PT
    land, case, device = (str(t or "") for t in (land, case, device))
    if not (device and land) and len(PT.package_families([case])) > 1:
        case = ""
    return tuple(t for t in (land, case, device) if t)


def unsure_items(res, got):
    """The review items by which a read may be another part's or doubts itself (UNSURE_READ), so nothing releases it."""
    return [str(r) for r in res.get("needs_review") or () if unsure_read(r) and not WORD_ONLY.fullmatch(str(r))
            and (HL.code_of(r) != "ds.pads_doubted" or "footprint" in got)]   # (pads of another source are no doubt)


def land_drawing_off(res, got):
    """What the PDF's land drawing prints otherwise than the read whose own pads were built ('... pad width 3.0 (the read:
    2.1)'; crosscheck.land_printed), or '': two reads can share one slip, the drawing's printed numbers do not."""
    return next((c["land_off"] for c in (res.get("cross_check") or {}).get("checks") or () if c.get("land_off")), "") if "footprint" in got else ""


def pins_in_text(res, job):
    """The read's symbol pins against the PDF's own text layer (ecadlib.pin_sources) -> its verdict."""
    from . import pin_sources as PS, pin_text
    pins = [(q.get("num"), q.get("name")) for q in (res.get("symbol") or {}).get("pins") or ()]
    data = job.get("data")
    # few_named, as variant_agrees and pinout_agrees apply it: a read that names two pins of eight and calls the
    # rest NC compared too little to release on (review 2026-11-23, 1.10). pin_sources: pin_text's check, then the
    # same text read in further ways where pypdf's plain text shows no pin table (2026-12-09)
    # part and package as variant_agrees passes them: the part number picks this part's table or column where a
    # family's datasheet prints one per device, the package (the part search's and the BOM's words, never the
    # read's own) where it prints one column per package
    package = package_texts(job.get("search_package"), job.get("search_case"), job.get("search_device")) \
        + ((str(job["bom_package"]),) if job.get("bom_package") else ())
    # the part search's description says whether the part is a crystal: its sheet has a note, not a pin table.
    # Not when the search listed the part number under several makers (as search_case: it may be another's part)
    said = None if job.get("search_several") else job.get("search_description")
    v = few_named(PS.check_pdf(data, pins, pin_count=(res.get("spec") or {}).get("pin_count"), part=job.get("part"),
                               package=package, blank=True, description=said), pins)
    other = pin_text.sister_doubt(pin_text.page_texts(data), v, job.get("part")) if v["status"] == "agreed" else \
        v["why"] if v.get("another") else None         # the table is headed only for a sister part, or is another package's:
    return dict(v, sister=other) if other else v       # it agrees, and proves nothing


def pads_unproven(cc, spec=None):
    """In plain words, which half of a read's footprint nothing separate confirmed, and why: [(half, why)] for the hold line
    (read_confirmed). cc: its cross-check record, not "agreed" and with no agreeing_reads."""
    from . import crosscheck as CC
    cc = cc or {}
    label = lambda fs: ", ".join(CC.LABEL.get(f, str(f)[:80]) for f in list(fs)[:4])
    if cc.get("package_doubt"):
        return [("package", str(cc["package_doubt"])[:240])]
    seconds = [c for c in cc.get("checks") or () if c.get("source") == "second read"]
    agreed = [c for c in seconds if c.get("status") == "agreed"]
    if any("web search" in str(c.get("same_pages") or "") for c in agreed):
        return [("package", "its drawing was found on the web, and only that same drawing was read twice")]
    if cc.get("unresolved"):
        return [("pads", f"the drawing could not be read in full ({label(cc['unresolved'])})")]
    if cc.get("uncompared") == ["pad_numbers"] or cc.get("numbers_left"):
        if any(c.get("pads_unnumbered") for c in agreed):
            return [("pads", "a second read gives them the same places and sizes, but found no pad numbers printed there")]
        return [("pads", "both reads may have taken the pad numbers from a view from below")]
    if cc.get("uncompared"):
        return [("pads", f"only one read gives the {label(cc['uncompared'])}")]
    if cc.get("pads"):
        return [("pads", "their places were copied from the drawing one by one, and nothing has checked them")]
    if agreed and not any("pin_positions" in (c.get("compared") or ()) for c in agreed) and (spec or {}).get("pin_positions"):
        return [("pads", "the second read does not say which pins are on which side")]
    if agreed and cc.get("reads_release") is False:
        return [("pads", "your assistant read the drawing twice and got the same numbers, and your settings ask for a person's look")]
    if agreed:
        return [("pads", "a second read agrees on only part of the numbers")]
    if seconds and any(c.get("no_answer") or "waiting" in str(c.get("why")) for c in seconds):
        return [("pads", "the second read of the drawing has no answer yet")]
    if seconds:
        return [("pads", "a second read of the drawing could not compare them")]
    if cc.get("status") == "self-checked":
        return [("package", "the only match is the standard package that the read itself named")]
    return [("pads", "no second source was compared with their size and place")]


def pins_unproven(v, d=None, hold=False):
    """The same for the symbol's pin names. v: the check against the PDF's text (pin_sources.check_pdf); d: the pinout
    drawing's verdict (pin_drawing), None when it was not asked; hold: the drawing agrees, but your assistant read it and
    [datasheet] agreeing_reads waits for a person."""
    v, short = v or {}, lambda x: re.sub(r"\s+", " ", str((x or {}).get("why") or "")).strip()[:200]
    said = f" ({short(v)})" if short(v) else ""
    if v.get("status") == "disagreed":
        return [("pin names", f"the PDF's pin table says something else{said}")]
    if v.get("doubt"):
        return [("pin names", f"the PDF's text also prints them with other numbers{said}")]
    text = f"no pin table in the PDF's text has them all{said}"
    if d is None:
        return [("pin names", text)]
    if hold:
        return [("pin names", f"{text}, and only your assistant compared them with the pinout drawing")]
    if d.get("status") == "disagreed":
        return [("pin names", f"the pinout drawing shows something else ({short(d)})")]
    if d.get("status") == "waiting":
        return [("pin names", f"{text}, and the pinout drawing has not been read yet")]
    return [("pin names", f"{text}, and the pinout drawing did not settle it" + (f" ({short(d)})" if short(d) else ""))]


def to_check(missing):
    """[(half, why)] as the end of the hold line: '; to check: the pads: ...; the pin names: ...', or ''."""
    said = list(dict.fromkeys(f"the {half}: {why}" for half, why in missing or ()))
    return f"; to check: {'; '.join(said)}" if said else ""


def read_confirmed(res, job, got, drawn=None, plain=None, missing=None, doubts=None):
    """Why a datasheet read may be released with no person's look, or None (it waits for one). Every half the read
    built must be confirmed by a source independent of the read itself (never a confidence score):
      footprint  the cross-check AGREED with an independent source (crosscheck.run: the standard table entry the BOM's
                 or the part search's package names, or a second read; never the table entry the read's own package
                 name picked, which only shows the read fits its own name)
      symbol     every named pin agrees, in one column of one table, with the PDF's own text layer (ecadlib.pin_text,
                 and ecadlib.pin_sources' further ways of reading that text)
    and no review item says the PDF or its drawing may not be this part's (UNSURE_READ), and no land drawing prints
    other pads (land_drawing_off).
    missing: a list that is given (half, why) for each half nothing confirmed, for the hold line. It releases nothing,
    and nothing more is asked of a model for it: once one half has failed, the pinout drawing is not read.
    doubts: a list that gets the reason when the pin table that agrees is another package's or a sister part's."""
    if not got:
        return None
    why, failed = [], False
    unsure, off = unsure_items(res, got), land_drawing_off(res, got)
    if unsure or off:
        if missing is None:
            return None
        failed = True
    if unsure and HL.code_of(unsure[0]) not in HL.DOUBTED:   # (a read that doubts itself, a drawing that prints other
        # pads: said in a line of their own)
        missing.append(("datasheet", "a person has to confirm that it is this part's" if not_this_part(unsure[0]) or
                        pinout_file(unsure[0]) else f"it may not be the right one ({unsure[0][:160]})"))
    if "footprint" in got or any(g.startswith("footprint") for g in got):
        cc = res.get("cross_check") or {}
        if cc.get("status") != "agreed":
            if not cc.get("agreeing_reads"):
                if missing is None:
                    return None
                failed = True
                missing.extend(pads_unproven(cc, res.get("spec")))
            else:
                why.append(f"footprint agrees with {AGREEING} ({cc['agreeing_reads']})")
        else:
            src = [c for c in cc.get("checks") or () if c.get("status") == "agreed"
                   and c.get("via") != "the read's package name" and not c.get("same_pages")]
            # (your assistant's own second read is not what agreed)
            how = src and (src[0].get("via") or src[0].get("source"))
            why.append("footprint agrees with " + ((f"{src[0].get('against')}" + (f" ({how})" if how and how not in
                                                    str(src[0].get("against")) else "")) if src else "the cross-check"))
    if "symbol" in got:
        if failed:                                    # held already: only the free check of the text, for the hold line
            drawn = None
        try:
            v = pins_in_text(res, job)
        except Exception:                             # (as before where nothing is held yet: the caller says it)
            if not failed:
                raise
            v = {"status": "unchecked"}
        if v.get("sister"):                           # a sister part's table (its supplies may be the other way round)
            if missing is not None:
                missing.append(("pin names", "the pin table that has them may be " + ("a sister part's, not this part's" if
                                v["status"] == "agreed" else "another package's, not this one's")))
            if doubts is not None:
                doubts.append(v["sister"])
            return None
        if v["status"] == "agreed":
            why.append(f"{v['pins']} pins agree with the {v.get('where', 'pin table')} on PDF page {v['page']} (text layer"
                       + (f", read from {v['via']}" if v.get("via") else "") + ")")
        elif plain and v["status"] == "unchecked" and not v.get("doubt"):   # a plain connector's numbers-only symbol
            why.append(plain)                              # (numbered_only): never beside a difference or a doubt
        elif v["status"] == "unchecked" and not v.get("doubt") and (res.get("cross_check") or {}).get("pins_reads") \
                == "agreed":
            # Oliver 2026-12-12: released, flagged. Oliver 2026-12-15: but only once the pinout drawing, read again from
            # pictures and checked in code (pin_drawing), agrees too, as for any part with no pin table in its text: two
            # agreeing reads by the same assistant were let past that check, and a drawing that disagrees, a check
            # still waiting or one that could not run holds the part as it would hold any other
            d = (drawn() or {}) if drawn is not None else {}
            if d.get("status") != "agreed":
                if missing is not None:
                    missing.extend(pins_unproven(v, None if failed else d))
                return None
            pages = d.get("pages") or ()
            why.append(f"pin names agree with {AGREEING}, and {d.get('why') or 'the pinout drawing agrees'}"
                       + (f" (PDF page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))})" if pages else ""))
        elif v["status"] == "unchecked" and not v.get("doubt") and drawn is not None:   # no pin table in the text: the pinout DRAWING, read
            d = drawn() or {}                                   # again from pictures and checked in code (pin_drawing)
            # the read's own symbol confirmed by your assistant's look at the drawing is the same assistant twice:
            # not independent (decision 2026-12-01, review 2026-11-25 D4); a KiCad symbol's check is another matter
            # Oliver 2026-12-12: released all the same when [datasheet] agreeing_reads = "release", flagged
            cc = res.get("cross_check") or {}
            if d.get("status") != "agreed" or d.get("via") == "assistant" and not cc.get("reads_release"):
                if missing is not None:
                    missing.extend(pins_unproven(v, d, hold=d.get("status") == "agreed"))
                return None
            why.append(f"{d['why']}, read again from pictures of PDF page{'s' if len(d.get('pages') or ()) > 1 else ''} "
                       f"{', '.join(map(str, d.get('pages') or ()))}" +
                       (f" by {AGREEING}" if d.get("via") == "assistant" else ""))
        else:
            if missing is not None:
                missing.extend(pins_unproven(v))
            return None
    return None if failed else "; ".join(why) or None


def cited_pages(res):
    """The datasheet pages a read took its package dimensions from, the most cited first."""
    dims = ((res or {}).get("sidecar") or {}).get("dimensions") or {}
    got = [d["page"] for d in dims.values() if isinstance(d, dict) and isinstance(d.get("page"), int)]
    return sorted(set(got), key=lambda p: (-got.count(p), p))


def land_pages(res):
    """The pages a read took its dimensions and its land from, in their order, eight at most."""
    side = (res or {}).get("sidecar") or {}
    return sorted({*cited_pages(res), *(p for p in side.get("land_pages") or () if isinstance(p, int))})[:8]


def cross_check_state(cc):
    """The part's cross-check record in the plan: status and summary, and pins: unchecked when no second source
    compared the symbol's pin names (crosscheck.pins_status, review R-RT-2)."""
    from . import crosscheck as CC
    out = {"status": cc["status"], "summary": CC.summary_line(cc)}
    if cc.get("pins") == "unchecked":
        out["pins"] = "unchecked"
    return out


def kicad_chain_types(chain, pin_map=None):
    """{pin number: KiCad type} of a KiCad symbol's (extends chain's) pins whose type an Altium .SchLib cannot hold
    (power_out, no_connect): recorded with the plan's symbol, so a KiCad export that reads the .SchLib back (the source
    not reachable, or changed since the release) puts them back. pin_map: the conversion's {KiCad number: plan number}."""
    out = {}
    for s in chain or []:
        for u in sexpr.find(s, "symbol"):
            for p in sexpr.find(u, "pin"):
                num = sexpr.first(p, "number")
                if num and len(p) > 1 and str(p[1]) in ("power_out", "no_connect"):
                    n = str(num[1]).strip('"')
                    out[str((pin_map or {}).get(n, n))] = str(p[1])
    return out


def kicad_only_types(pins):
    """{pin number: KiCad type} for the pins whose type an Altium .SchLib cannot hold: power_out (Altium has one Power
    type) and no_connect (Altium has none, an NC pin is Passive there). The KiCad export puts them back on the read-back
    symbol, so ERC sees the rail a regulator's output drives."""
    k = {"power_out": "power_out", "nc": "no_connect"}
    return {str(q["num"]): k[t] for q in pins or [] if q.get("num") not in (None, "")
            for t in [SL._ptype(q.get("type"))] if t in k}


def pad_table_problems(spec):
    """A datasheet pad table's check errors as review lines ("datasheet pad table: ..."): why no footprint was built,
    in words the release check and ecadlib.messages explain (with the fix: ecadlib fp-edit)."""
    if not spec.get("pad_table"):
        return []
    from . import footprint_adv as FA
    try:
        errs = [p["message"] for p in FA.check_pad_table(spec) if p["level"] == "error"]
    except Exception:                                 # a table the layout rejects: footprint_gen.build says why
        return []
    names = sorted({str(p.get("number")) for p in spec["pad_table"].get("pads") or [] if p.get("number")},
                   key=lambda n: (len(n), n))
    return [f"datasheet pad table: {m}" + (f" - pads named {', '.join(names[:8])}{' ...' if len(names) > 8 else ''}"
                                           if m.startswith("no pad numbered 1") and names else "") for m in errs]


# what a part search said of the line's part, and of what its LCSC number is: a triage row's cells
_PART_SAID = ("src_mpn", "src_description", "src_description_from", "src_package", "src_package_from", "src_package_device",
              "src_package_said", "src_dims", "src_dims_from", "src_height", "src_ratings", "src_manufacturer",
              "src_manufacturer_from", "src_makers", "src_several", "src_datasheet", "src_datasheet_from", "src_datasheet_more")
_NUMBER_SAID = ("src_lcsc", "src_lcsc_mpn", "src_lcsc_package")


def _searched(row, cells=_PART_SAID + _NUMBER_SAID):
    """What the part search answered for a line, from its triage row; {} when it gave nothing."""
    return {k: row[k] for k in cells if (row or {}).get(k)}


def _last_answer(st, ln, row):
    """The row a part whose BOM cells did not change is built or looked at with -> (row, holds kept). What this run's part
    search has no words for (it failed, or lists the part or its LCSC number no more) is what the last run that had some
    was told, kept in the part's state: a search that failed never takes back a hold an earlier answer raised, nor renames
    a released part. A part an older ecadlib built has no such answer in its state: while the search gives none, the holds
    that quote one stay with it."""
    last, kept = st.get("searched"), []
    if not row.get("src_description"):
        row = {**row, **_searched(last, _PART_SAID)}
        if ln.get("manufacturer"):                 # the maker the BOM names now is its pick between several
            row.update(src_several="", src_manufacturer="")
    if not _searched(row, _NUMBER_SAID):
        row = {**row, **_searched(last, _NUMBER_SAID)}
    for v in st.get("verify") or []:
        number = re.search(r"LCSC (?:number )?C\d", v)
        if (number or "part search" in v) and not v.startswith("package: only this BOM") \
                and not _searched(row, _NUMBER_SAID if number else _PART_SAID):
            kept.append(v)
    st["searched"] = _searched(row)
    return row, kept


def _looked_up_by(cells):
    """The part number and the LCSC number a line is looked up by; None when it has neither: such a line has no answer."""
    both = tuple(str(cells.get(k) or "").strip() for k in ("mpn", "lcsc"))
    return both if any(both) else None


def _keep_holds(st, holds):
    """Holds that quote a part-search answer nobody gives now stay with the part; the next run asks them again."""
    if new := [v for v in holds if v not in st["verify"]]:
        st["verify"] += new
        st["rerun_clashes"] = [*(st.get("rerun_clashes") or []), *new]


def _line_given(st):
    """The BOM line a part was built from as its state keeps it (Run.resolve); {} when an older ecadlib kept none."""
    line = (st.get("given") or {}).get("line") if isinstance(st.get("given"), dict) else None
    return line if isinstance(line, dict) else {}


def built_anew(st, ln, index, held=False):
    """Why a finished part whose fingerprint still fits is built again, or "": an error stopped its checks last time; or
    something it was built from and that the fingerprint does not hold is another now: the BOM line's description or
    manufacturer (they choose the symbol, the kind of part and the listing: stress test 2026-12-22, a 'DIODE ZENER' put
    right to 'DIODE STANDARD' stayed ready with the Zener's symbol), any other column when one holds the part ('Package'), or
    what a symbol or footprint in a library of the user's own holds (one put right under its old name was never taken). A state of an older ecadlib that kept no record of
    one says nothing of it. held: the part waits for a person, who puts right what holds it: a symbol's name, a remark, a designator
    (what a re-run added is asked again anyway: line_clashes)."""
    if st.get("cut_short"):
        return f"an error stopped its checks last time ({st['cut_short']})"
    line, plain = _line_given(st), lambda t: " ".join(str(t or "").split()).casefold()
    for cell in ("description", "manufacturer") if line else ():
        if plain(line.get(cell)) != plain(ln.get(cell)):
            return f"its {cell} in the BOM changed"
    if line and plain(line.get("other_cells")) != plain(ln.get("other_cells")) and \
            any(re.search(r"\bcolumn ['\"]", str(v)) for v in st.get("verify") or ()):
        return "its BOM line changed in a column that may hold it"
    given = [str(v) for v in st.get("verify") or () if v not in (st.get("rerun_clashes") or ())] if held and line else []
    for cell in ("libref", "mpn_cell", "other_cells", *(["designator"] if any("designator" in v for v in given) else [])) if given else ():
        if plain(line.get(cell)) != plain(ln.get(cell)):
            return "its BOM line changed in a cell that may hold it"
    for half in ("symbol", "footprint"):
        rec = st.get(half) or {}
        ref = str(rec.get("source") or "").partition("local:")[2]
        if ref and rec.get("content") and index.content(half, ref) not in ("", rec["content"]):
            return f"the {half} {ref} in your library changed"
    return ""


def _fingerprint(item, ln, row):
    """What the part is built from, the BOM's cells as they are typed: a part number read from the Value (mpn_from) is no
    cell of its own, so a part released before ecadlib read it there stays as it was released (a held one is built again)."""
    return json.dumps([item["symbol"]["ref"], item["footprint"]["ref"], None if ln.get("mpn_from") else ln.get("mpn"), ln.get("lcsc"), ln.get("value"),
                       ln.get("footprint"), ln.get("datasheet"), row.get("local_symbol"), row.get("local_footprint")])


def built_from(st):
    """The BOM cells a part was built from -> {"mpn", "lcsc", "value", "footprint", "datasheet"}, read from its fingerprint
    (st["key"]), with its "description" and "manufacturer", or None: change control compares them with the released
    revision's (the last two only for a part the line, as it is now, builds no more: change_gate.WORDS)."""
    try:
        cells = json.loads(st.get("key") or "null")
    except ValueError:
        return None
    if not isinstance(cells, list) or len(cells) != 9:
        return None
    line = _line_given(st)
    return {k: str(v or "").strip() for k, v in [*zip(("mpn", "lcsc", "value", "footprint", "datasheet"), cells[2:7]),
                                                 *((k, line.get(k)) for k in ("description", "manufacturer") if line)]}


BUILD_REV = 11             # bump when a source's conversion changes what it writes (1: before the build_rev stamp; 3: descriptions;
#                            4: EasyEDA asked last, so a part held on EasyEDA is built again from the other sources;
#                            5: EasyEDA's land refused for a lead a held read lists, and asked after a batch read;
#                            6: a choke or array has its own symbol file, not the one plain parts share;
#                            7: a held part's saved state gets the datasheet read's summary for its Description;
#                            8: curved, cut and slanted KiCad pads, copper round unplated holes and paste on plated ones, for Altium;
#                            9: a maker's ordering letters after KiCad's name read from its list, so such a part is no longer held;
#                            10: a ceramic's or a coil's own number decides its symbol, not a word on the line;
#                            11: a passive's ratings from columns of their own in its Description, parts held for no reason freed)


def _built_now(st, rules):
    """True when this ecadlib (version and BUILD_REV) built the part with these rules. A held part built otherwise is
    built again on the next run: it is not in the library yet, and keeping it would make the release check judge the
    old version's models and fields (silk not cut back, no Description). Ready parts are kept as they are (updates
    never change a library's parts behind its back; `--refresh` rebuilds them)."""
    from .rebuild import rules_hash
    bw = st.get("built_with") or {}
    return bw.get("ecadlib") == __version__ and st.get("build_rev") == BUILD_REV and bw.get("rules_sha256") == rules_hash(rules)


SECOND_READ_RUNS = 5        # runs that ask for a second read the API never answered; then only --refresh does


def second_read_owed(state, old, reader):
    """Names of the held parts built while the API gave no answer to their cross-check's second read (an HTTP 400, 429 or
    5xx, no connection): the next run builds them again, which asks for that read alone (the first read and every answer
    given are cached). Without it the part counted as finished and waited for a person for good (review 2026-12-22). At
    most SECOND_READ_RUNS runs in a row ask; none without a key, offline or for an estimate; never a part a person or
    another check has since made ready."""
    if reader is None or not getattr(reader, "key", None) or getattr(reader, "offline", False) or \
            getattr(reader, "estimate_only", False):
        return set()
    return {n for n, st in (state or {}).items() if isinstance(st, dict) and (old.get(n) or {}).get("status") == "held"
            and 0 < ((st.get("second_read") or {}).get("no_answer") or 0) < SECOND_READ_RUNS}


def _done(st, out):
    return all(st.get(k) and (Path(out) / st[k]["file"]).exists() for k in ("symbol", "footprint"))


OWN_UNIT = {"Resistors": ("R", "kKMG"), "Capacitors": ("F", "pnuµμ"), "Inductors": ("H", "nuµμ")}


METRIC_SIZE_MARK = re.compile(r"(?:0402|0603|1005|1608|2012|2520|3216|3225|4532|5025|5750|6332)\s*M(?:etric)?", re.I)


def passive_value(raw, cat):
    """A BOM value in the part type's own unit ('10kΩ', '100nF', '600R' is no inductance) or bare with a prefix only
    that type uses ('10k' resistor, '100n' cap, '4.7u' cap / inductor) -> float, else None: a bare number or EIA code
    ('104', '1002', '0.1') and another unit ('3.3V', '600R@100MHz' bead, '2A') are no value of it."""
    from .kicad_index import read_value
    if METRIC_SIZE_MARK.fullmatch(str(raw).strip()):   # '0603M', '1608M': a metric chip size, not 603 / 1608 megohm
        return None
    v, used, u, _ = read_value(raw)
    unit, prefixes = OWN_UNIT[cat]                     # (used: the multiplier the number was read with, never just the
    return v if v is not None and (u == unit or not u and used and used in prefixes   # next letter: '10 kOm' was 10)
                                   and str(raw)[:1].isdigit()) else None


_BARE_OHMS = re.compile(r"(\d+(?:\.\d+)?)((?:\s*(?:±|\+/-)?\s*\d+(?:\.\d+)?\s*%)?(?:\s+\d+(?:/\d+|\.\d+)?\s*m?W)?)")
# a resistance written in no chip code's way: '10k', '4k7', '220R', '100 Ω' (an R inside is a code's too: '4R7', '49R9')
_OHM_STYLE = re.compile(r"(\d+(?:[.,]\d+)?\s*(?:[kKM]\d*\s*(?:[Ω\u2126]|[Oo]hms?)?|[rR]|[Ω\u2126]|[Oo]hms?))"
                        r"(?:\s*(?:±|\+/-)?\s*\d+(?:\.\d+)?\s*%)?")
_R_REF = re.compile(r"R\d{1,5}")
_UNIT_HEADER = re.compile(r"(?i)ohm|Ω|\bk\b|\bM\b|unit|resist|multipl|\bval(?:ue)?\b|[(\[]")
from .stdparts import IMPERIAL as _IMPERIAL
_WATT_FRACTIONS = (0.05, 0.0625, 0.063, 0.1, 0.125, 0.2, 0.25, 0.33, 0.5, 0.75)


def _e_series(digits):
    """True when a whole number is a resistance of the E24 / E96 series ('100', '499', '2150', '1000'), not a
    chip code or a slip ('103', '472', '1002')."""
    sig = digits.lstrip("0").rstrip("0")
    return bool(sig) and len(sig) <= 3 and (int(sig.ljust(3, "0")) in RC.E96 or (len(sig) <= 2 and int(sig.ljust(2, "0")) in RC.E24))


def bare_ohms(raw, ohm_style=False):
    """A resistor Value written as a plain number, with at most a tolerance and a power after it ('22', '4.7',
    '49.9 1%', '0') -> ohms, when it can be nothing else: a number with a decimal point, of one or two digits, or
    zero is no chip code (those are three or four whole digits). A fraction a power rating is written as ('0.25',
    '0.125') is not read. A three- or four-digit whole number ('100', '2150') is ohms only on a BOM that writes its
    other resistors with a unit (ohm_style, see mark_plain_ohms) and when it is an E24 / E96 resistance; on any
    other BOM '100' may be the code for 10 ohm, so it stays unread (None)."""
    m = _BARE_OHMS.fullmatch(str(raw or "").strip())
    if not m:
        return None
    n = m.group(1)
    if not n.strip("0."):
        return 0.0
    if "." in n or len(n) <= 2:
        return None if float(n) in _WATT_FRACTIONS else float(n)
    if len(n) <= 4 and ohm_style and _e_series(n) and n not in _IMPERIAL:
        return float(n)
    return None


def _no_ohms(digits):
    """A three- to five-digit Value that shows its list does not write plain ohms: a chip size ('0603'), or a number that
    is no resistance as it stands but one as a chip code ('103', '472', '1002'). '400' and '660' are neither: an odd
    value somebody typed says nothing about the others (589 real lists, 2026-12-22: ten such values, no code at all)."""
    from .mpn_decode import _eia
    return digits in _IMPERIAL or not _e_series(digits) and _e_series(str(_eia(digits) or 0))


def mark_plain_ohms(lines, value_header=""):
    """Sets ln['plain_ohms'] (ohms) on the BOM lines whose plain-number Value is read as a resistance (bare_ohms),
    which passive_description then describes. Only a line whose every designator is R<number>, and only when nothing
    on the BOM says the number may mean something else:
    - the Value header or another column of the line names a unit or a second value ('Value (kOhm)', a 'Unit' or
      'Resistance' column; not a price's or a stock's: 'Unit Price (USD)'): the number is not the whole value;
    - the line has a part number that mpn_decode does not read, or reads as another value (a '22' on a 22k part);
    - the line's description names another resistance;
    - any other line of the same Value, footprint and part number (they are built as one part) fails one of these.
    A three- or four-digit number counts only when the line's part number says the same resistance, or on a BOM that
    writes two or more of its resistors in a way that is no code ('10k', '4k7', '220R', '49.9', '22') and holds no chip
    code or chip size as a resistor Value (_no_ohms)."""
    from . import mpn_decode as MD
    from .altium_export import description_agrees
    if re.search(r"(?i)ohm|Ω|\bk\b|\bM\b|unit|[(\[]", str(value_header or "")):
        return

    def refs(ln):
        return [t for t in re.split(r"[\s,;/|]+", str(ln.get("designator") or "")) if t]

    def val(ln):
        return str(ln.get("value") or "").strip()
    rs = [ln for ln in lines if refs(ln) and all(_R_REF.fullmatch(t) for t in refs(ln))]
    values = [val(ln) for ln in rs]
    def shows(v):
        m = _OHM_STYLE.fullmatch(v)
        return bool(re.search("[1-9]", m.group(1)) if m else bare_ohms(v))       # ('0R', '0': the same in every style)
    style = sum(map(shows, values)) >= 2 and not any(
        re.fullmatch(r"\d{3,5}", v) and v.strip("0") and _no_ohms(v) for v in values)

    def reads(ln):
        mpn = str(ln.get("mpn") or "").strip()
        v = bare_ohms(val(ln), style or bool(mpn))                    # (the number below says which reading is right)
        if v is None or ln not in rs:
            return None
        if mpn:
            d = MD.decode(mpn)
            if not d or d.get("kind") != "R" or d.get("value") is None or abs(d["value"] - v) > 0.011 * max(abs(d["value"]), abs(v)):
                return None
        if any(_UNIT_HEADER.search(str(h)) and not T.admin_header(h) for h in T.other_cells(ln)):
            return None
        if description_agrees(ln.get("description"), "Resistors", v) is False:
            return None
        return v
    key = lambda ln: (val(ln), str(ln.get("footprint") or "").strip(), str(ln.get("mpn") or "").strip().upper())
    bad = {key(ln) for ln in lines if _BARE_OHMS.fullmatch(val(ln)) and reads(ln) is None}
    for ln in rs:
        v = reads(ln)
        if v is not None and key(ln) not in bad:
            ln["plain_ohms"] = v


_FILLER_DESC = re.compile(r"https?:|www\.|\.com\b|\.org\b|datasheet|data sheet|legible|refer to|see (page|the|module|sheet|section|table|fig)|todo|\bpossibly\b|"
                          r"\bmaybe\b|\bperhaps\b|\bnot an?\b|\?|\bpage \d|ecadlib|easyeda|jlceda|lceda|converted|generated by|review before use|approved|release|without review|engineering|could not|cannot|unable to|ignore (all |any )?(previous|prior)|"
                          r"\b(not (stated|given|printed|specified|available|found)|unknown|unresolved|none|tbd)\b", re.I)
_VAGUE_DESC = {"integrated circuit", "datasheet", "data sheet", "ic", "component", "device"}
_NA_DESC = re.compile(r"(?<![\w.])N/?A(?![\w.])")      # case-sensitive: "5 nA" is a current
DESC_NEEDS_OTHER_PROOF = True      # a read's summary may fill the Description only when something besides two agreeing reads of the
#                                  same PDF confirmed the pads (a table entry, KiCad's land, the printed land text): else the empty Description
#                                  stays the last hold on a wrong land (12-22 stress test: 34 of 98 same-mistake reads got out). Set False to drop it.
DS_DESC_SOURCE = "the datasheet read's one-line summary"


# a read whose PDF may not be the exact part's: its summary can describe another part, so it is never used
_DOUBTFUL_PDF = ("ds.unnamed", "ds.web_search", "ds.from_folder", "ds.assistant_pdf", "ds.other_maker")


def datasheet_description(res):
    """The one-line summary a datasheet read wrote for its symbol (function, key ratings, package), cut to one short line;
    None when it is empty, too short to say anything, or tool filler. The part's own words from the maker's sheet: used
    only when no part search, KiCad symbol or EasyEDA part has a description (12-22: 81 of 169 TI/ST chips read from a
    datasheet with no distributor key were held only for \"Description is empty\")."""
    if any(HL.code_of(l) in _DOUBTFUL_PDF for l in (res or {}).get("needs_review") or []):
        return None                                   # the PDF may be another part's: leave Description empty
    sym = (res or {}).get("symbol") or {}
    text = "".join(c for c in str(sym.get("description") or "") if unicodedata.category(c) not in ("Cc", "Cf"))
    text = " ".join(text.split())[:200].strip()
    if re.match(r"[=+\-@\t]", text) or re.search(r"</?[A-Za-z!][^>]*>|&\w+;|\{\{|\$\(|`", text):    # a spreadsheet formula, markup, a template
        return None
    return text if len(text) >= 8 and not _FILLER_DESC.search(text) and not _NA_DESC.search(text) and _PART_NOUN.search(text) and text.lower().strip(" .") not in _VAGUE_DESC else None


_KIND_WORDS = {"transistor": ("Transistors",), "mosfet": ("Transistors",), "diode": ("Diodes",), "resistor": ("Resistors",),
               "capacitor": ("Capacitors",), "inductor": ("Inductors",), "crystal": ("Crystals",), "oscillator": ("Crystals", "ICs"),
               "connector": ("Connectors",)}
_PKG_WORD = re.compile(r"(?<![A-Za-z0-9])((?:SOT|SOIC|SOP|SSOP|TSSOP|MSOP|VSSOP|QFN|VQFN|WQFN|DFN|LQFP|TQFP|QFP|BGA|WLCSP|SMA|SMB|SMC|"
                       r"SOD|TO|DIP|PDIP|LGA|DSBGA|VSON|WSON|SON|TSOT|SC)-?\d[\w-]*)", re.I)


# what a description has: a word for what the part is. Text with none (\"See datasheet\", \"Not legible\", a web address, a row of
# dashes) says nothing and leaves Description empty (held), as today.
_PART_NOUN = re.compile(r"\b(amplifiers?|amp|op-?amps?|comparators?|regulators?|ldos?|converters?|controllers?|drivers?|"
                        r"transceivers?|receivers?|transmitters?|buffers?|gates?|inverters?|multiplexers?|mux|demux|switch(?:es)?|"
                        r"sensors?|detectors?|references?|supervisors?|monitors?|microcontrollers?|mcus?|processors?|"
                        r"memory|eeprom|flash|sram|dram|fpga|cpld|adcs?|dacs?|timers?|oscillators?|clocks?|rtc|isolators?|"
                        r"optocouplers?|photocouplers?|filters?|expanders?|decoders?|encoders?|latch(?:es)?|registers?|"
                        r"counters?|diodes?|transistors?|mosfets?|fets?|igbts?|thyristors?|tvs|suppressors?|rectifiers?|"
                        r"leds?|modules?|chargers?|protectors?|limiters?|switches|arrays?|bridges?|accelerometers?|gyroscopes?|"
                        r"imu|codecs?|translators?|potentiometers?|photodiodes?|phototransistors?|beads?|thermistors?|varistors?|buzzers?|"
                        r"buttons?|pushbuttons?|ic|esd|power-management|pmic|transformers?|inductors?|capacitors?|resistors?|crystals?|resonators?|fuses?|"
                        r"connectors?|headers?|relays?|socs?|phy|ethernet|usb|uart|spi|i2c)\b", re.I)


def pads_proved_elsewhere(st, cc):
    """False when the copper being built is the read's own land and nothing but the reads vouch for it. A land that is
    not the read's (a standard or KiCad land built from tables, or one confirmed against KiCad's) is proof. For the
    read's own land only a check that looked at the pads counts, and not a second read of the same PDF: the PDF's
    printed land text, or another source that agreed on 'pads'. A table entry that compared body size, pitch and lead
    span is not (12-22 stress test)."""
    src = str((st.get("footprint") or {}).get("source") or "")
    if not src.startswith("datasheet"):
        return True
    for c in (cc or {}).get("checks") or []:
        if c.get("status") != "agreed":
            continue
        if c.get("source") == "pdf land text" or (c.get("source") != "second read" and "pads" in (c.get("agreed") or ())):
            return True
    return False


def description_fits(text, item, ln, st=None):
    """A read's summary used for a Description must agree with what was built: any package it names is the part's own
    (footprint name or BOM package), and a kind of part it names (transistor, diode ...) is the library folder it is
    in. A summary of another part, or text that is not a description, never reaches the part (12-22 attack)."""
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    low = text.lower()
    if not _PART_NOUN.search(text):
        return False
    ic_like = re.search(r"\b(drivers?|controllers?|arrays?|isolators?|protection|gate|switch|module|regulator|converter|amplifier|"
                        r"sensor|reference|source|bridge)\b", low)          # '60 V MOSFET driver' is an IC, not a transistor
    for word, cats in _KIND_WORDS.items():
        if re.search(rf"\b{word}s?\b", low) and cat and cat not in cats and not (cat == "ICs" and ic_like):
            return False
    fp = item.get("footprint") or {}
    sfp = (st or {}).get("footprint") or {}          # the land as built: its name is not on the item yet inside a run
    pool = re.sub(r"[^A-Z0-9]", "", " ".join(str(v) for v in (fp.get("kicad"), fp.get("ref"), fp.get("name"), sfp.get("name"),
                                                           _named_land(sfp),
                                                           (ln or {}).get("package"), (ln or {}).get("footprint")) if v).upper())
    for m in _PKG_WORD.finditer(text):
        tok = re.sub(r"[^A-Z0-9]", "", m.group(1).upper())
        if tok not in pool:
            return False
    return True


def passive_description(item, st, ln):
    """A resistor / capacitor / inductor no source described, in a distributor's words from its own BOM line: 'RES 10kΩ
    1% 0603', 'CAP 100nF 16V X7R 0402' (value, tolerance, voltage, dielectric, power, package; nothing guessed). ''
    for any other part, or a value that is not a number: only a source describes those."""
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    raw = str(_par(item).get("Value") or ln.get("value") or "").strip()
    v = passive_value(raw, cat) if cat in RU.PASSIVES and raw else None
    if v is None and cat in ("Capacitors", "Inductors") and raw:     # '100N', '4N7', '10U': BOM capitals
        v = passive_value(raw.lower(), cat)
    if v is None and cat in ("Resistors", "Capacitors") and raw:     # 'CAP CER 0.1UF 50V X7R 0805', 'R_10K_0603': the value among its words
        from .stdparts import stated_value
        said = stated_value(raw, cat[0])
        v = passive_value(said, cat) if said else None
        raw = f"{said} {raw.replace('_', ' ')}" if said else raw
    if v is None and cat == "Resistors" and ln.get("plain_ohms") is not None and _BARE_OHMS.fullmatch(raw):
        v = ln["plain_ohms"]                                        # '22', '4.7', '100' beside '10k' (mark_plain_ohms)
        from . import mpn_decode as MD                              # the built part's own number, once more: a code
        mpn = str(_par(item).get("Manufacturer Part Number") or "").strip()   # that reads another value, or none
        d = MD.decode(mpn) if mpn else None
        if mpn and (not d or d.get("value") is None or abs(d["value"] - v) > 0.011 * max(abs(d["value"]), abs(v))):
            return ""
        raw = _BARE_OHMS.fullmatch(raw).group(1) + "R" + _BARE_OHMS.fullmatch(raw).group(2)
    if v is None:
        return ""
    pkg = next((p for p in (package_of(str(t or "").split(":")[-1]) for t in (
        (st.get("footprint") or {}).get("name"), item.get("footprint", {}).get("kicad"), ln.get("footprint"),
        _named_land(st.get("footprint")))) if p), "")
    f = RU.line_fields(dict(ln, value=raw), cat, pkg)
    value = RU.fmt_number(v, cat, "si_unit") + ("Ω" if cat == "Resistors" else "")
    if two_readings(raw):                                           # '4,700 pF' is held, 4.7 pF or 4.7 nF: as the BOM has it
        value = re.match(r"[\d,\s]+\w*", raw).group(0)
    if cat == "Resistors" and two_ohms(raw) and not RC._filled(_par(item).get("Manufacturer Part Number")):
        value = raw.split()[0]                                      # (and 'R100', 100 or 0.1 ohm)
    beside = _ratings_beside(item, ln, cat)
    return " ".join(x for x in (f["cat3"], value, *(f[k] or beside.get(k) for k in ("tolerance", "voltage", "dielectric", "power")), pkg) if x)


def _ratings_beside(item, ln, cat):
    """The ratings a part without a number gets in columns of their own, on any of its lines (mpn_decode.ratings_beside); {} for one with a
    number, which says what it is. Two lines that say two are held (altium_export.to_rows)."""
    from . import mpn_decode as MD, release_check as RC
    kind, out = {"Resistors": "R", "Capacitors": "C", "Inductors": "L"}.get(cat), {}
    if kind and not RC._filled(_par(item).get("Manufacturer Part Number")):
        for line in (ln, *(x for x, _ in ln.get("other_lines") or ())):
            for k, v in MD.ratings_beside(line, kind).items():
                out[k] = out.get(k) or v
    return out


def _with_ratings(item, ln):
    """The BOM's own words for a resistor, capacitor or inductor without a part number ('Ceramic capacitor'), and behind them the ratings that
    only a column of their own says ('Ceramic capacitor 10% 16V X7R'). A voltage in the words may be the circuit's ('3.3V rail')."""
    from . import mpn_decode as MD
    from .change_diff import electrical_facts
    cat, desc = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1], str(item.get("description") or "").strip()
    beside = {k: v for k, v in _ratings_beside(item, ln, cat).items() if v}
    if not beside:
        return desc
    kind = {"Resistors": "R", "Inductors": "L"}.get(cat, "C")
    value, words = (MD.ratings_in(t, "", kind) for t in (ln.get("value"), desc))
    volts = {v for v, unit in electrical_facts(desc) if unit == "V"}
    new = [v for k, v in beside.items() for short in [{"tolerance": "tol", "voltage": "volts", "dielectric": "diel", "power": "watts"}[k]]
           if value.get(short) is None and (MD.ratings_in(v, "", kind)[short] not in volts if short == "volts" else words.get(short) is None)]
    return " ".join([desc, *new])


def _land_source(fp):
    """A footprint record's source when it names the land: KiCad's library, the standard table, the person's own library
    or a land saved in the workspace (local:Lib:Name), a package spec somebody picked (spec:Name); '' for one that names
    none (easyeda:C1206 is an LCSC number, datasheet: a file). origin: what an old shared-store record was made from."""
    src = str((fp or {}).get("origin") or (fp or {}).get("source") or "")
    return src if src.startswith(("kicad:", "standard:", "local:", "spec:")) else ""


def _named_land(fp):
    """The name of the land a footprint record was built from ('standard:Resistor_SMD:R_0603_1608Metric' ->
    R_0603_1608Metric), whatever source it came from (_land_source); for a land built from a datasheet read, the package
    the read identified (read_package); '' when neither names one. Every check that compares the land with the BOM line
    or the part search reads it here (audit 2026-12-21, SEC-21 and REL-2: each had its own test for KiCad's and the
    standard table's lands, so a wrong land from the person's own files was compared with nothing and released)."""
    return _land_source(fp).split(":")[-1] or str(((fp or {}).get("read") or {}).get("name") or "")


def _named_lib(fp):
    """The library that land is in ('Resistor_SMD'), or ''."""
    src = _land_source(fp)
    return src.split(":")[-2] if src.count(":") >= 2 else ""


def _two_pads(fp):
    """False when the land built is known to have more than two pads: a person's own array or sense resistor land can be
    named by its size alone (RES_2512_SENSE, CAY16_1206)."""
    return (fp.get("pads") or 2) == 2


def _own_named(fp):
    """The land's name is the person's own (their library, a saved land, a package spec): not always KiCad's spelling."""
    return _land_source(fp).startswith(("local:", "spec:"))


def is_kicad_source(source):
    """A symbol or footprint taken from the KiCad libraries (CC-BY-SA 4.0), not generated or from your own files."""
    return str(source or "").startswith("kicad:")


def kicad_origin(item, half):
    """The half of a plan item came from the KiCad libraries: it keeps the KiCad licence, credit and NOTICE."""
    return is_kicad_source((item.get("source") or {}).get(half))


ASSISTANT_READ = "datasheet: a person compares this read with the PDF"    # the hold on a read your assistant made


def assistant_holds(st):
    """A half your assistant picked (resolve.choose, approve=False) keeps the part with a person however often it is
    built again, and so does a part built onto a symbol file that pick wrote."""
    for k in ("symbol", "footprint"):
        rec = st.get(k) or {}
        if rec.get("chosen_by") == "assistant" and HL.assistant_pick(k, rec) not in (st.get("verify") or []):
            st.setdefault("verify", []).append(HL.assistant_pick(k, rec))


def write_notice(out, items):
    """<out>/NOTICE.txt naming the third-party terms of what the plan holds (KiCad CC-BY-SA, EasyEDA's credit);
    removed again when nothing from those sources is left. Returns the path written, else None."""
    from . import easyeda_convert as EC, kicad_export as KX
    srcs = [str(s or "") for it in items for s in (it.get("source") or {}).values()]
    kicad = any(kicad_origin(it, h) for it in items for h in ("symbol", "footprint"))
    text = (KX.KICAD_NOTICE if kicad else "") + \
           (f"Parts converted from EasyEDA: {EC.CREDIT}. Keep this credit if you share the library.\n"
            if any(s.startswith("easyeda:") for s in srcs) else "")
    f = Path(out) / "NOTICE.txt"
    if not text:
        if f.is_file() and f.read_text(encoding="utf-8").startswith(("Parts of this library come from", "Parts converted from")):
            f.unlink()
        return None
    if f.is_file() and not f.read_text(encoding="utf-8").startswith(("Parts of this library come from", "Parts converted from")):
        return None                            # a NOTICE.txt you wrote is yours: never overwritten
    if not f.is_file() or f.read_text(encoding="utf-8") != text:
        write_text_atomic(f, text)
    return f


ALTERNATE = "variant alternate part"


def alternate_footprint(ln, st):
    """A project variant's alternate part (Kind=2, altium_project.apply_variant) keeps the base part's footprint:
    Altium's variation names no footprint for the alternate, and alternates usually share the land. When it does
    not (LM358DR SOIC-8 -> MCP6002T-I/MS, an MSOP), the part would be built on the wrong land, so the line is held
    for a person unless the alternate's own data confirms the land: its footprint was built from its own datasheet
    read, a person chose it (`ecadlib resolve`), or its datasheet read names the same checked package as the
    inherited footprint (stdparts.identify == stdparts.footprint_for). -> (verify line, review line); (None, None)
    for any other line."""
    from . import stdparts as SP
    fp = str(ln.get("footprint") or "").strip()
    if ln.get("altium_mpn_source") != "Alternate" or not fp:
        return None, None
    mpn, rec = ln.get("mpn") or "(no part number)", st.get("footprint") or {}
    if rec.get("chosen") and rec.get("chosen_by") != "assistant":
        return None, f"{ALTERNATE} {mpn}: footprint chosen by a person"
    if st.get("alt_own_land") and str(rec.get("source") or "").startswith(("datasheet:", "standard:")):
        return None, f"{ALTERNATE} {mpn}: footprint built from its own datasheet read, not the base part's {fp}"
    try:
        want = SP.footprint_for([fp])[0]
    except Exception:
        want = None
    own = st.get("alt_read_package")
    if want and own == want:
        return None, (f"{ALTERNATE} {mpn}: the base part's footprint {fp} kept: {mpn}'s datasheet read names the same "
                      "package")
    mk, ms = SP.mpn_size(ln.get("mpn"), ln.get("manufacturer", ""))   # a passive whose part number codes its chip size (RC0603FR..,
    if ms and not SP.own_land_name(fp):                # GRM155..): that size and kind on a plain chip land (R-FX10-5)
        m = re.match(r"^(R|C|L)_(\d{4,5})_\d{4,5}Metric$", want or "")
        kind, size = (m.group(1), m.group(2)) if m else (st.get("kind"), SP.chip_size(fp, strict=True))
        if size == ms and kind == mk:
            return None, f"{ALTERNATE} {mpn}: the base part's footprint {fp} kept: {mpn} codes the same {ms} {mk} chip"
    return (f"{ALTERNATE} {mpn}: footprint {fp} is the base part's (an Altium variant names no footprint for its "
            "alternate)" + (f", and {mpn}'s datasheet read names {own}" if own else "") +
            f": check {mpn} comes in that package, or give the alternate its own footprint"), None


def explicit_mount_pads(spec):
    """How many unnumbered copper pads the read's pad table itself calls mounting / shield pads (role mount or
    shield, on the row or default_pad): the release check holds any other unnumbered copper pad (R-SY-2)."""
    t = (spec or {}).get("pad_table") or {}
    base = t.get("default_pad") or {}
    n = 0
    for p in t.get("pads") or []:
        q = dict(base, **{k: v for k, v in p.items() if v is not None})
        if str(q.get("number") if q.get("number") is not None else "").strip() == "" and q.get("type") != "npth" \
                and q.get("role") in ("mount", "shield"):
            n += 1
    return n


def value_unchecked(item, st, ln):
    """'value not checked ...' for a resistor, capacitor or inductor whose Value nothing compared with its part number:
    no ordering code reads the number (mpn_decode) and no source's text on it names a value (audit 2026-12-21, P10:
    'not read' went out like 'agrees'). A note, no hold: most such lines are right; but a number in which a value code
    stands and none of its readings is the Value holds the line (mpn_decode.code_clash: 47uH with SRN4018-100M)."""
    from . import mpn_decode as MD
    from .altium_export import description_values
    cat, par = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1], _par(item)
    mpn, value = str(par.get("Manufacturer Part Number") or "").strip(), str(par.get("Value") or "").strip()
    if cat not in _KIND_WORD or not mpn or T.placeholder_mpn(mpn) or not RC._filled(value) or MD.decode(mpn):
        return None
    itself = T.norm_mpn(mpn) == T.norm_mpn(value)      # (the Value is the number: the value its description names is compared)
    if itself and not (value := next(iter(description_values(ln.get("description"), cat).values()), "")):
        return None
    if not itself and description_values((st.get("found", {}).get("description") or ("",))[0], cat):     # value_clash compared it
        return None
    fixed = cat != "Resistors" or MD._may_be("R", ln.get("designator"))[1]                # (RV1: a potentiometer's number has other codes)
    if "one of the two is wrong" in str(ln.get("bom_hold") or ""):                          # ('Samsung CL10B104KB8NNNC': said already)
        return None
    if fixed and (clash := MD.code_clash(mpn, value, cat)):
        return f"BOM line {ln.get('designator') or '?'}: {clash.replace('Value', 'the description says', 1) if itself else clash}"
    if itself:
        return None
    return f"value not checked against the part number: nothing the tool reads says which value {mpn} is"


LCSC_UNREAD = "not compared with the BOM line: no part search said which part it is"


def lcsc_unread(st, ln):
    """'LCSC number ... not compared ...' for a part whose BOM line gives an LCSC number that no part search answered
    for (audit 2026-12-21, P5: offline or refused, the released part carried another part's number unsaid)."""
    number = P.lcsc_number(ln.get("lcsc"))
    if not number or st.get("lcsc_compared") == ln.get("lcsc"):
        return None
    return f"LCSC number {number} {LCSC_UNREAD}"


def lcsc_similar(item, st, ln):
    """The note for an LCSC number listed as a part whose number only looks like the BOM's (AMS1117-3.3 on an NCP1117ST33T3G
    line), and for a resistor, capacitor or inductor of another number whose listing says no value to compare with."""
    from . import mpn_decode as MD
    from .altium_export import description_values
    number, listed, package, says = [*(st.get("lcsc_part") or ()), "", "", "", ""][:4]
    if not listed or number != ln.get("lcsc"):
        return None
    cat, how = _passive(item), MD.listing_differs(ln, listed, package)
    if cat in _KIND_WORD:
        said = [v for c in dict.fromkeys((cat, "Resistors")) for v in description_values(str(says or ""), c)]    # (a bead's ohms)
        return _lcsc_is(ln, listed) if how and ln.get("mpn") and not said else None
    return _lcsc_is(ln, listed) if how == "similar" else None


NUMBER_FROM = "the BOM line gives none: its"     # (said once for the run too: reports.review_doc)


def lcsc_silence(items, state, log=print):
    """When no part search answered for any LCSC number of the BOM (offline, refused), that is said once for the run (here
    and in review.md) and not on every part as a thing to check; the fact stays in each part's notes in plan.json."""
    told = [(it["librarian"], n) for it in items for n in (it.get("librarian") or {}).get("review") or [] if LCSC_UNREAD in n]
    if not told or any(st.get("lcsc_compared") for st in state.values()):
        return
    for lib, n in told:
        lib["review"].remove(n)
        lib["notes"].append(n)
    log(f"  no part search answered for the BOM's LCSC numbers: {len(told)} not compared with their lines")


def apply_state(item, st, ln):
    """Copy a part's state into its plan item: model files, sources, filled-in fields, what was tried."""
    for k in ("symbol", "footprint"):
        if st.get(k):
            item[k]["file"] = st[k]["file"]
            if k == "symbol":                          # the pin types Altium cannot hold (power_out, no_connect)
                if st[k].get("kicad_types"):
                    item[k]["kicad_types"] = dict(st[k]["kicad_types"])
                else:
                    item[k].pop("kicad_types", None)
                if st[k].get("pin_names"):             # names the source does not have (write_pin_names)
                    item[k]["pin_names"] = dict(st[k]["pin_names"])
                else:
                    item[k].pop("pin_names", None)
            if k == "footprint":
                item[k]["kicad_mod"] = st[k].get("kicad_mod")
                if st[k].get("mount_pads"):            # the pad table's own unnumbered mounting pads (R-SY-2)
                    item[k]["mount_pads"] = st[k]["mount_pads"]
                else:
                    item[k].pop("mount_pads", None)
                if st[k].get("model"):                 # where its 3D model came from (EasyEDA's STEP, with the credit)
                    item[k]["model"] = st[k]["model"]
                else:
                    item[k].pop("model", None)
                was = item[k].get("bom_ref") or item[k].get("ref")
                if st[k].get("name") and st[k].get("renamed_from") == was:     # another footprint has the BOM's name
                    item[k]["bom_ref"], item[k]["ref"] = was, st[k]["name"]
    item["source"] = {k: (st.get(k) or {}).get("source") for k in ("symbol", "footprint")}
    if (cells := built_from(st)):                      # the BOM line it was built from (change control)
        item["built_from"] = cells
    else:
        item.pop("built_from", None)
    par, fields = _par(item), {}
    if ln.get("datasheet", "").startswith("http"):
        _set_par(item, "ComponentLink2Description", "Datasheet"); _set_par(item, "ComponentLink2URL", ln["datasheet"]); fields["ComponentLink2URL"] = ln.get("datasheet_from") or "BOM"
    elif par.get("ComponentLink2URL"):
        fields["ComponentLink2URL"] = "LCSC datasheet URL pattern (not fetched)"
    elif "datasheet" in st.get("found", {}):
        u, w = st["found"]["datasheet"]
        _set_par(item, "ComponentLink2Description", "Datasheet"); _set_par(item, "ComponentLink2URL", u); fields["ComponentLink2URL"] = w
    if not par.get("Supplier Part Number 1") and "lcsc" in st.get("found", {}):     # an LCSC number the BOM did not give
        v, w = st["found"]["lcsc"]
        _set_par(item, "Supplier 1", "LCSC"); _set_par(item, "Supplier Part Number 1", v); fields["Supplier Part Number 1"] = w
        if not par.get("ComponentLink1URL"):
            _set_par(item, "ComponentLink1Description", "LCSC")
            _set_par(item, "ComponentLink1URL", f"https://www.lcsc.com/product-detail/{v}.html"); fields["ComponentLink1URL"] = w
    if not RC._filled(par.get("Manufacturer")) and "manufacturer" in st.get("found", {}):   # empty, or "-" / "N/A"
        v, w = st["found"]["manufacturer"]
        _set_par(item, "Manufacturer", v); fields["Manufacturer"] = w
    credits = [st["found"]["credit"]] if "credit" in st.get("found", {}) else []   # EasyEDA asks for credit on every reuse
    kicad = [k for k in ("symbol", "footprint") if kicad_origin(item, k)]
    if kicad:                                    # so does KiCad's CC-BY-SA library
        credits.append((K.KICAD_CREDIT, f"KiCad library {' and '.join(kicad)}"))
    if credits:
        _set_par(item, "Library Credit", "; ".join(v for v, _ in credits)); fields["Library Credit"] = "; ".join(w for _, w in credits)
    if not str(item.get("description") or "").strip() and "description" in st.get("found", {}):
        item["description"], fields["Description"] = st["found"]["description"]
    if str(item.get("description") or "").strip():
        item["description"] = _with_ratings(item, ln)
    else:                                                       # no source gave one: a passive's own BOM line, else
        desc = passive_description(item, st, ln)                # empty (held: a person types it); never made up
        if desc:
            item["description"], fields["Description"] = desc, "the BOM line's value and package"
        elif st.get("connector") or st.get("connector_doubt") is not None:
            from .connectors import words
            item["description"], fields["Description"] = words(st["footprint"].get("source")), "the footprint's name"
    if not str(item.get("description") or "").strip() and "datasheet_description" in st.get("found", {}):
        said = st["found"]["datasheet_description"]             # the read's own summary, last of all, and only if it
        if description_fits(said[0], item, ln, st) and not (st.get("two_reads_only") and DESC_NEEDS_OTHER_PROOF):                 # agrees with what was built (package, kind of part)
            item["description"], fields["Description"] = said
            _set_par(item, "Description Source", f"{said[1]} (not checked against a second source)")   # in the library file too
    if ln.get("value_from_mpn"):                 # the BOM had no Value: read from the part number (mpn_decode)
        fields["Value"] = ln["value_from_mpn"]
    if ln.get("mpn_from"):                       # the BOM has no part number: read from the Value (bom_triage)
        fields["Manufacturer Part Number"] = f"{NUMBER_FROM} {ln['mpn_from']}"
    if st.get("no_bom_part"):                   # a mounting hole / test pad: no maker part (release check)
        item["no_bom_part"] = st["no_bom_part"]
        if not str(item.get("description") or "").strip():
            item["description"], fields["Description"] = _first_up(st["no_bom_part"].split(":")[0]), "the standard symbol and its KiCad land"
    else:
        item.pop("no_bom_part", None)
    item["field_sources"] = fields
    item["verify"] = list(st.get("verify", []))
    alt_hold, alt_note = alternate_footprint(ln or {}, st)
    unread = value_unchecked(item, st, ln)
    for hold in (alt_hold, unread if str(unread).startswith("BOM line ") else ""):
        if hold:
            item["verify"].append(hold)
    if st.get("cross_check"):                     # ecadlib.crosscheck: agreed / disagreed (held) / unchecked / skipped
        item["cross_check"] = dict(st["cross_check"])
    else:
        item.pop("cross_check", None)
    item["librarian"] = {"tried": st.get("tried", []), "passive": bool(st.get("passive")),
                         "review": [n for n in dict.fromkeys(st.get("review", []) + item.get("bom_notes", []) +
                                                             [alt_note, unread, lcsc_unread(st, ln), lcsc_similar(item, st, ln)])
                                    if n and n not in item["verify"]],              # (a hold is not said again as a note)
                         "notes": [n for k in ("symbol", "footprint") for n in (st.get(k) or {}).get("notes", [])]}
    if st.get("land_check"):                      # a KiCad footprint against the maker's drawing (kicad_land_check)
        item["librarian"]["land_check"] = dict(st["land_check"])
    if st.get("kicad_pair"):
        item["librarian"]["kicad_pair"] = st["kicad_pair"]
    for k in ("connector", "connector_doubt"):    # the footprint every line of a connector without a part number names, or what holds it
        if st.get(k):
            item["librarian"][k] = st[k]


def review_rows(items):
    rows = []
    for it in items:
        why = [f"no {k} found" for k in ("symbol", "footprint") if not it[k].get("file")]
        if why:
            why += it["librarian"]["tried"]
        why += [h for h in it.get("hold_reasons", []) if not re.match(r"files: no (symbol|footprint) model", h)] + it["librarian"]["review"]
        ch = it.get("change") or {}
        if ch.get("state") == "held":              # change control: the released revision stays until a person approves
            why.append(f"change to released r{ch.get('base')} held ({ch.get('summary')}): {part_cmd('show', 'plan.json', it['name'])}")
        rows.append({"part": it["name"], "status": it["status"], "symbol_from": it["source"]["symbol"] or "",
                     "footprint_from": it["source"]["footprint"] or "", "needs_human": "yes" if why else "",
                     "why": "; ".join(dict.fromkeys(why)), "tried": "; ".join(it["librarian"]["tried"]),
                     "cross_check": (it.get("cross_check") or {}).get("status", "")})
    return rows


def refresh_review(plan, items):
    """review.csv / .md / .html again after a person changed the plan outside a librarian run (resolve, release-check
    --allow, review, approve), so they say what plan.json says. Only where a librarian run wrote them."""
    out = Path(plan).parent
    if not (out / "review.md").is_file():
        return
    try:
        bom = str(out / json.loads((out / "library.lock.json").read_text(encoding="utf-8"))["bom"]["file"])
    except (OSError, ValueError, KeyError, TypeError):
        bom = str(plan)
    write_review(review_rows(items), out, bom, items)


def write_review(rows, out, bom, items=None):
    """review.csv (machine columns, unchanged), review.md and review.html (ecadlib.reports: outcome first, held parts
    with a plain reason and the next step). items: the plan items (default: <out>/plan.json, written just before)."""
    out = Path(out)
    with open(out / "review.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = SS.DictWriter(f, fieldnames=list(rows[0]) if rows else ["part"])
        w.writeheader(); w.writerows(rows)
    if items is None:
        try:
            items = json.loads((out / "plan.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            items = [{"name": r["part"], "status": r["status"], "source": {"symbol": r["symbol_from"], "footprint": r["footprint_from"]},
                      "librarian": {"tried": r["tried"].split("; ") if r["tried"] else [], "review": []}} for r in rows]
    src = lambda s: M.SOURCES.get((s or "-").split(":")[0], "none")
    counts = {}
    for r in rows:
        k = (src(r["symbol_from"]), src(r["footprint_from"]))
        counts[k] = counts.get(k, 0) + 1
    from . import reports
    details = ["### Where the parts came from", "", "| Symbol from | Footprint from | Parts |", "|---|---|---|"]
    details += [f"| {a} | {b} | {n} |" for (a, b), n in sorted(counts.items())]
    details += ["", "### What was tried, per part", ""] + [f"- **{r['part']}**: " + ("; ".join(reports.tried_line(t) for t in r["tried"].split("; ")) or "-") for r in rows]
    details += CC.review_lines(rows)          # which datasheet parts were cross-checked, agreed, or held
    held_ch = [i for i in items if (i.get("change") or {}).get("state") == "held"]
    if held_ch:                               # change control: what a refresh wanted to change in released parts
        details += ["", "### Changes to released parts, held", "",
                    "The released revision is kept. `ecadlib part show plan.json PART` shows the change; "
                    "`ecadlib part approve` / `reject` decides it.", ""]
        for i in held_ch:
            ch = i["change"]
            details.append(f"- **{i['name']}** (r{ch.get('base')} kept, {', '.join(f'{n} {c}' for c, n in (ch.get('classes') or {}).items())})")
            details += [f"  - {c['class']}: {c['text']}" for c in (ch.get("changes") or [])[:8]]
            if len(ch.get("changes") or []) > 8:
                details.append(f"  - ... {len(ch['changes']) - 8} more")
    from . import ds_route
    details += ds_route.review_lines(out)     # datasheet reads: model, pages, tokens and USD per answer
    from . import fallbacks
    reports.write_review_files(items, out, bom, details, fallbacks.take())


def _desc_label(row):
    """Who wrote the part search's description: LCSC/JLCPCB for the unofficial routes, else the official API's name."""
    src = row.get("src_description_from") or row.get("src") or ""
    return "LCSC/JLCPCB" if src in ("", "jlcpcb_search", "lcsc_search", "easyeda") else src


def handoff_says(reader, progress):
    """The datasheet hand-off ("save the PDF to ...") prints above the live progress line, never through the
    per-step log (on a terminal that log keeps only a few lines)."""
    hand = getattr(getattr(reader, "store", None), "handoff", None)
    if hand is not None and hasattr(getattr(progress, "t", None), "write"):
        hand.say = progress.t.write


def run(bom, libs=(), out="out/librarian", sources=None, refresh=None, refresh_index=False, allow=(), offline=False,
        cache="out/http_cache", rate=0.5, providers=None, http=None, api_key=None, log=print, gen_step=True,
        rules=None, user=None, datasheet_batch=False, reader=None, progress=None, reason="",
        generated=(), lookup=None, keep_picked=False):
    """Whole pipeline; returns the plan items. datasheet_batch: parts that reach the datasheet source are read as one
    Message Batch after every other source ran (reader: a ready datasheet.Reader, e.g. for --no-wait / --estimate). refresh: None = resume, [] = redo all, [names] = redo those
    (keep_picked: not a symbol that somebody picked: `ecadlib rebuild`, whose lock has no inputs for it).
    rules: library rules (a loaded dict or a path); None uses the ecadlib.toml found from `out` (defaults when none).
    sources: None = the rules' [sources] order. user: who gives the --allow (default: approvals.identity()); reason:
    why (recorded with the user in the ledger: release_check.record_allow).
    progress: a term.Progress-like object (start(name) / done(name, status, detail)) for the per-part line.
    lookup: progress(done, total, label), called before each line is looked up; raising there stops the run."""
    out = Path(out)
    rules = RU.resolve(rules, out)
    lines, mapping = T.read_bom(bom, RU.bom_columns(rules))       # first: an unreadable BOM writes nothing
    if not lines:                                                 # (no -o folder, no HTTP cache)
        raise ValueError(f"{bom}: the BOM has a header but no part rows")
    from . import mpn_decode as MD                                # an empty R / C Value from its part number's code
    MD.fill_lines(lines)                                          # (RC0603FR-0710KL: 10kΩ); a Value it contradicts held
    mark_plain_ohms(lines, (mapping or {}).get("value"))          # '22', and '100' beside '10k', are ohms
    out.mkdir(parents=True, exist_ok=True)
    from . import migrate as MG, rebuild as LK           # versioned files (backed up, migrated) and library.lock.json
    MG.open_folder(out, log=log)
    plan_f = out / "plan.json"
    from .kicad_export import load_plan              # a plan.json here that is some other JSON: said, not built over
    old = {i["name"]: i for i in load_plan(plan_f)} if plan_f.exists() else {}
    from .altium_export import keep_apart, prior_names   # a part keeps its name when a line is added above it
    keep_apart(lines, old.values())
    sources = list(sources) if sources is not None else list(rules["sources"]["order"])
    if not P.unofficial_allowed(rules) and "easyeda" in sources:
        sources.remove("easyeda")                      # [providers] unofficial = false: no undocumented endpoints
        log("  easyeda source skipped: [providers] unofficial = false")
    http = http or CachedHTTP(cache, min_interval=rate, offline=offline, timeout=60)
    bad = set(sources) - set(SOURCES)
    if bad:
        raise ValueError(f"unknown sources {sorted(bad)}; use {','.join(SOURCES)}")
    from .approvals import load_policy
    load_policy(out)                                   # a broken approval policy stops the run before anything is written
    if "standard" in sources and "kicad" in sources and sources.index("standard") < sources.index("kicad"):
        sources.remove("standard")                     # never ahead of the KiCad library
        sources.insert(sources.index("kicad") + 1, "standard")
    if "standard" in sources and "datasheet" in sources and sources.index("datasheet") < sources.index("standard"):
        from .llm import run as LR                     # rail prefer_standard: a guided (smaller) model reads datasheets
        if LR.wants(rules, "prefer_standard", probe=not offline):   # only for what the offline standard parts can't build
            sources.remove("standard")
            sources.insert(sources.index("datasheet"), "standard")
    from . import timing as TI                       # wall time per step (timing.jsonl, `ecadlib status`)
    t_run = time.time()
    log(f"  BOM: {T.columns_note(lines, mapping)}")
    log(f"  BOM: {len(lines)} lines; looking them up in your libraries and the part sources (triage) ...")
    index = KiCadIndex(libs, generated=generated)    # generated: those of libs that are the workspace's own footprints
    from . import plugins as PL                      # providers: None = [providers] order, else P.DEFAULT_ORDER
    provs = [c(http) for c in PL.select(providers, rules, default=P.DEFAULT_ORDER)]
    rows = T.triage(lines, index, provs, http, **({"progress": lookup} if lookup else {}))
    T.write_reports(rows, mapping, provs, http, out / "triage", bom)
    t_build = time.time()
    TI.record(out, "triage", t_run, t_build, new_run=True, bom=Path(bom).name, lines=len(lines))
    state_f = out / "librarian_state.json"
    from .fsutil import build_record                 # cut short / null / a part's record that is a number: said, exit 2
    state = build_record(out)
    made_from = {}
    items = A365.plan(lines, pd.DataFrame(rows, dtype=str).fillna("") if rows else None, rules=rules,
                      prior=prior_names(old.values()), made_from=made_from)
    from . import ds_assistant as DA
    from .approvals import plan_workspace
    theirs = DA.assistant_bom(bom, plan_workspace(plan_f))    # its datasheet links are the assistant's choice
    DA.mark_bom(plan_f, theirs)                      # (approvals._policy_elsewhere)
    for it in items if theirs else ():               # (datasheet.datasheet_urls)
        it["bom_from"] = "assistant"
    from . import change_gate as CG                  # change control: released parts are compared with their ledger head
    gate = CG.Guard(out, "librarian", rules=rules, user=user, log=log)
    gate.begin(list(old.values()))
    if reader is None and "datasheet" in sources:
        reader = D.Reader(out, cache, api_key, rules, http, batch=datasheet_batch, log=log)
    handoff_says(reader, progress)
    if reader is not None and offline and not getattr(reader, "replay", None):   # --offline: nothing goes to the model
        reader.offline, reader.key = True, None                                # (a replay of recorded answers sends nothing)
    r = Run(out, http, index, libs, list(sources), api_key, Path(cache) / "kicad_library_index.json", refresh_index, gen_step, rules,
            reader)
    r.released = gate.released_lands(items)
    owed = set()                                 # reader = "assistant": parts that waited on a read now answered are
    if getattr(reader, "assistant", None) is not None:   # built again, though otherwise finished (a second read's
        from . import ds_assistant as DA         # answer was never used: the part was skipped as done, 2026-12-01)
        owed = (DA.answered(reader.assistant, state) | DA.still_waiting(reader.assistant, state)
                | DA.forget_replaced(reader.assistant, reader.results))
    unanswered = {n: st["second_read"]["no_answer"] for n, st in state.items()
                  if isinstance(st, dict) and (st.get("second_read") or {}).get("no_answer")}
    if unanswered and r.reader is None and "datasheet" in sources and not offline:   # (made as src_datasheet makes it)
        try:
            r.reader = D.Reader(r.out, Path(r._kicad_args[0] or r.out / "cache").parent, r.api_key, r.rules, r.http)
        except D.DatasheetError:                   # no usable key or settings: the read itself says so, if one is needed
            pass
    owed |= second_read_owed(state, old, r.reader)
    todo, looked, asked = [], [], {}
    own_lines = {n: ([lines[i] for i in at], [rows[i] for i in at]) for n, at in made_from.items()}
    from . import resolve as RV
    from . import fp_edit as FE                  # hand edits of pad tables (ecadlib fp-edit): one made since a part was
    try:                                         # built is what the person asked to have built
        edits = FE.load(out)
    except FE.DamagedEdits:                      # (put_datasheet holds the parts it builds)
        edits = {}
    edit_of = lambda it: FE.for_part(edits, it["name"], _par(it).get("Manufacturer Part Number"))
    told = {k: rec["searched"] for rec in state.values() if rec.get("searched") and (b := built_from(rec)) and
            (k := _looked_up_by(dict(b, mpn=b["mpn"] or _line_given(rec).get("mpn"))))}      # (one read from the Value too)
    for rec in state.values():                   # ... and of the numbers on a part's other lines
        for x, was in _line_given(rec).get("other_lines") or ():
            if _looked_up_by(x):
                told.setdefault(_looked_up_by(x), _searched(was))
    for it in items:
        ln, row = _line_for(it, *own_lines[it["name"]])
        if others := _other_lines(ln, *own_lines[it["name"]], told=told):
            ln = dict(ln, other_lines=others)
        if not it["footprint"]["ref"]:
            it["footprint"]["ref"] = AL.lib_name(it["name"])
        fpr, st = _fingerprint(it, ln, row), state.get(it["name"])
        heard, never = bool(_searched(row, _PART_SAID)), bool(st) and "searched" in st and not _searched(st["searched"], _PART_SAID)
        waits = []
        if st and st.get("key") == fpr:             # the same cells: the last answer still says what the part is
            row, waits = _last_answer(st, ln, row)
        elif last := told.get(_looked_up_by(ln)):   # another cell changed, not the numbers looked up: it says so too (a
            row = _last_answer({"searched": last}, ln, row)[0]     # search that failed released a part held for its number)
        asked[it["name"]] = ln, row
        own_symbol_ref(it, ln, str(row.get("src_description") or ""))   # before a resumed part is skipped: the same
        looked.append((it, ln, row, fpr, waits, heard and never))       # Library Ref as when built
    crossed = crossed_symbols(items, old, state)
    for it, ln, row, fpr, waits, answered in looked:
        st = state.get(it["name"])
        redo = (refresh is not None and (not refresh or it["name"] in refresh)) or it["name"] in owed | crossed
        was = old.get(it["name"]) or {}             # (a part only change control holds waits for a person, not for a build)
        held = bool(st) and was.get("status") == "held" and \
            not all(str(h).startswith(RC.CHANGE_HOLD) for h in was.get("hold_reasons") or [""])
        if not redo and st and st.get("key") == fpr and _done(st, out) and (why := built_anew(st, ln, index, held) or (
                "its pads were edited by hand" if FE.unbuilt(edit_of(it), st) else "") or (
                "a BOM of yours gives its datasheet link now" if not theirs and was.get("status") == "held" and any(
                    DA.LINK_LINE in str(x) for k in ("verify", "review") for x in st.get(k) or ()) else "") or (
                f"its part number is read from the {ln['mpn_from']} now" if was.get("status") == "held" and ln.get("mpn_from")
                and _line_given(st).get("mpn") != ln["mpn"] else "")):
            log(f"  {it['name']}: {why}: built again")
            redo = True
        answered = held and answered                # built while the part search failed
        stale = held and not _built_now(st, rules) or answered
        if stale and st.get("key") == fpr and _done(st, out) and not redo:
            bw = st.get("built_with") or {}
            why = ("built with no answer from the part search, which has one now" if answered else
                   f"built by ecadlib {bw['ecadlib']}" if bw.get("ecadlib") and bw["ecadlib"] != __version__ else
                   "built with other rules" if st.get("build_rev") == BUILD_REV else "built by an older ecadlib")
            log(f"  {it['name']}: held, {why}: built again, so its models, fields and release check are this version's")
        if st and st.get("key") == fpr and _done(st, out) and not redo and not stale and not FS.unchecked_share(st.get("footprint")):
            st["skipped"] = True
            if (was.get("symbol") or {}).get("ref") and was["symbol"].get("file") == st["symbol"]["file"]:   # kept as built, so
                it["symbol"]["ref"] = was["symbol"]["ref"]          # under the Library Ref its file holds: not a new one this
                it["comment"] = was.get("comment", it.get("comment"))       # run's words would give it (the part search silent today)
            # review 2026-12-06 (R3): the fingerprint leaves out the cells only the clash holds read (description,
            # manufacturer, the part search's row), so a ready part stays as built; the holds are asked again
            # a half a person picked that waits for its approval, or was rejected, is not the released part's: that one is
            # asked (review 5: the released part was held for the pick's own question, and the approval refused for it)
            kept = {k: RV._plan_half(was, k) for k in ("symbol", "footprint") if (st.get(k) or {}).get("chosen")
                    and (was.get("source") or {}).get(k) not in (None, st[k].get("source"))}
            picks = {k: st[k] for k in kept}
            st.update({k: v for k, v in kept.items() if v})
            for k in ("symbol", "footprint"):              # (what the file on disk is, for the parts that share it)
                r.written.setdefault(str(out / st[k]["file"]), st[k])
            kind = passive_kind(it, ln, str(row.get("src_description") or ""))
            r.drawn_as(st, ln, finished=True)
            line_clashes(st, it, ln, row, kind, rerun=True)
            own = r.own_land_hold(st, it, ln, row, kind)
            _keep_holds(st, [*waits, *([own] if own else [])])
            if (st.get("symbol") or {}).get("chosen") and not gate.build_held(it["name"]):     # (else the record is the one of a pick that
                r.older_pick(st, it, ln, row, kind)                                             # waits or was refused: no question of this part)
            st.update(picks)
            if (st.get("land_check") or {}).get("owed"):  # finished but for the look: no key was set, or only its price was asked
                r.looks_after.append((st, it, ln, row))
        else:
            todo.append((it, ln, row, fpr, waits))
    redone = [old[it["name"]] for it, *_ in todo if it["name"] in old]
    if redone:                                 # a hand edit of a released part is held (kept) before it is built again
        gate.keep_edits(redone)
    keeps, released = {}, {}
    for it, *_ in todo:
        old_st = state.get(it["name"]) or {}
        released[it["name"]] = gate.released_picks(it["name"], old_st)
        keeps[it["name"]] = keep = {k: rec for k, rec in gate.picks_kept(it["name"], old_st).items() if (out / rec["file"]).exists()}
        for rec in keep.values():          # a chosen file another part shares is reused, never overwritten by its fetch
            r.written.setdefault(str(out / rec["file"]), rec)
        if "footprint" in keep and old_st.get("symbol"):
            keep["footprint"].setdefault("chosen_under", old_st["symbol"].get("source"))     # (picked_under)
    r.log = log
    rec = LK.Recorder(http)                    # what each part fetched, for library.lock.json
    if todo:
        log(f"  finding symbols and footprints for {len(todo)} part(s) (sources: {', '.join(sources)}) ...")
    if progress is not None:
        progress.total = len(todo)
    from . import kicad_land_check as KL
    noes = {}                                  # part -> its last record, where a look had found its KiCad footprint wrong

    def save_state():                          # finished parts survive a cancel or a kill (a datasheet batch not sent
        held = {id(w[0]) for w in r.waiting + r.looks_after}   # or a drawing not looked at yet is not finished)
        write_text_atomic(state_f, json.dumps({k: noes.get(k, v) if id(v) in held else v for k, v in state.items()
                                               if id(v) not in held or k in noes}, indent=2))     # (an earlier no is never forgotten)
        MG.write_stamp(out, ["librarian_state"])
    saved = time.time()
    try:
        for n, (it, ln, row, fpr, waits) in enumerate(todo, 1):
            if progress is not None:
                progress.start(it["name"])
            elif len(todo) > 3:
                log(f"  [{n}/{len(todo)}] {it['name']}")
            with rec.part(it["name"]):
                st = r.resolve(it, ln, row, keeps[it["name"]], again=not keep_picked and refresh is not None and (not refresh or it["name"] in refresh))
            if (no := KL.earlier_no(state.get(it["name"]))) and not st.get("land_check"):   # (its look comes after the reads)
                st["land_before"], noes[it["name"]] = no, state[it["name"]]
            letters = (state.get(it["name"]) or {}).get("order_code") or {}
            if not st.get("symbol") and letters.get("mpn") == _par(it).get("Manufacturer Part Number"):      # (KiCad out of reach: the released
                st["order_code"] = letters                                       # part is still asked by them: change_gate._words_fit)
            st["key"], st["skipped"] = fpr, False
            LK.stamp_state(st, rec.take(it["name"]), rules)
            st["build_rev"], st["searched"] = BUILD_REV, _searched(row)
            _keep_holds(st, waits)
            if edit_of(it):                        # (a part whose land another source gave asked no edit: built all the same)
                st["edit"] = FE.stamp(edit_of(it))
            if released[it["name"]]:
                st["released_picks"] = released[it["name"]]
            state[it["name"]] = st
            if progress is not None:
                gone = [k for k in ("symbol", "footprint") if not st.get(k)]
                progress.done(it["name"], "held" if gone else "ready",
                              f"no {' or '.join(gone)} yet" if gone else "symbol and footprint found")
            if time.time() - saved > 2:
                save_state()
                saved = time.time()
    except BaseException:                      # stopped (job_status cancel, Ctrl+C): keep what is finished
        if todo:
            save_state()
        raise
    r.flush_datasheets(log, record=rec)        # --datasheet-batch: one batch for every part that got this far
    try:
        r.land_looks(rec)
    except BaseException:                      # stopped: the parts not looked at yet are not finished
        save_state()
        raise
    if reader is not None and getattr(reader, "estimate_only", False):   # what a price is due for, beside the reads
        reader.last_estimate = D.add_looks(dict(reader.last_estimate or {}), D.owed_looks(state), rules, D.read_looks(state, D.owed_looks(state)))
    for it, *_ in todo:                        # how many runs in a row the API gave the second read no answer
        got = state[it["name"]].get("second_read")
        if got and it["name"] in unanswered and not (refresh is not None and (not refresh or it["name"] in refresh)):
            got["no_answer"] = unanswered[it["name"]] + 1
    if getattr(r.reader, "assistant", None) is not None:   # [datasheet] reader = "assistant": what waits for it
        from . import ds_assistant as DA
        wait = DA.index(r.reader.assistant, r.reader.assistant_asked)
        if wait:
            log(f"  {len(wait)} datasheet read(s) wait for your assistant: {r.reader.assistant / DA.README} says how "
                "to answer them; then run this again")
    for it in items:
        if state.get(it["name"]):
            assistant_holds(state[it["name"]])
    if todo:
        save_state()                           # a stop while the summary is logged keeps them too
    from . import ledger as LG                 # the library lock across the whole block, then plan.lock (fsutil's order):
    with LG.locked(out), _decisions_lock(plan_f):   # the gate steps below let go of their own hold between settle and baseline
        # decisions people recorded while this run looked parts up (the web UI,
        old = _fresh_decisions(old, plan_f)    # `ecadlib approve`) are kept, not overwritten with the run's old copy
        for it in items:
            apply_state(it, state[it["name"]], dict(_line_for(it, *own_lines[it["name"]])[0], other_lines=asked[it["name"]][0].get("other_lines")))
            for k in DECISIONS:                                  # decisions people made survive re-runs
                if old.get(it["name"], {}).get(k):
                    it[k] = old[it["name"]][k]
            prev = old.get(it["name"]) or {}
            for k, was in (prev.get("merged_from") or {}).items():   # `ecadlib dedupe --merge` pointed this half at a keeper
                if k in ("symbol", "footprint") and it[k].get("ref") == was.get("ref") and (prev.get(k) or {}).get("file") \
                        and RC._path(out, prev[k]["file"]).exists():
                    it[k] = dict(prev[k])
                    it.setdefault("merged_from", {})[k] = was
            log(f"  {'skip ' if state[it['name']].get('skipped') else 'done ' if _done(state[it['name']], out) else 'open '}"
                f"{it['name']:<28} sym={it['source']['symbol'] or '-'}  fp={it['source']['footprint'] or '-'}")
        state = {k: v for k, v in state.items() if k in {i["name"] for i in items}}
        for n in set(allow) - set(state):
            log(f"  --allow {n}: not a part in this plan (names are the plan's Part Numbers)")
        write_text_atomic(state_f, json.dumps(state, indent=2))
        lcsc_silence(items, state, log)
        from . import house_style as HS                 # new parts in your house style (house_style.json, [style] apply)
        prof = HS.active(rules, out)
        if prof:
            styled = HS.adapt_items(items, prof, rules)
            if styled:
                log(f"  style {len(styled)} part(s) written in your house style (descriptions, value formats)")
        gate.skipped = {n for n, st in state.items() if st.get("skipped")}
        gate.built = set(state) - gate.skipped
        gate.settle(items)                         # held changes put the released files and fields back first
        for it in items:                           # and those are asked what the part search says is drawn wrong: a new
            if (it.get("change") or {}).get("state") == "held" and it["name"] in asked:        # build with no symbol says nothing
                kept = {"symbol": {"source": (it.get("source") or {}).get("symbol")}}
                clash = symbol_clash(kept, asked[it["name"]][1], {"lcsc": asked[it["name"]][0].get("lcsc")})
                if clash and clash not in (it.get("verify") or []):
                    it["verify"] = [*(it.get("verify") or []), clash]
        if any([pick_waits(it, state.get(it["name"]) or {}, gate.ledger.proposal(it["name"])) for it in items if it["name"] in gate.picks]):
            write_text_atomic(state_f, json.dumps(state, indent=2))
        t_check = time.time()
        TI.record(out, "build", t_build, t_check, parts=len(todo))
        checks = RC.apply(items, out, allow, rules=rules)
        from . import ai_review as AR               # [review] ai_reviewer (off by default): a look at held parts
        passed = AR.review(items, out, rules, cache=cache, log=log) if AR.mode(rules) != "off" else {}
        if passed:
            checks = RC.apply(items, out, allow, rules=rules, ai=passed)
        if allow:                                  # record who gave the --allow, so approvals can refuse self-approval
            from .approvals import identity, post_check, stamp_allow
            stamp_allow(items, allow, identity(user, cwd=out))
            RC.record_allow(items, out, allow, identity(user, cwd=out), reason, via="librarian --allow")   # the proof
            post_check(items, out, checks)                         # the allow block needs (review 2026-11-23, 2.4)
        gate.baseline(items)                       # parts released for the first time: revision 1 in the ledger (a new
                                                   # part with a released part's MPN is compared with it first)
        gate.retire([n for n in old if n not in {i["name"] for i in items}], f"no longer in the plan ({Path(bom).name})")
        CG.record_bom_usage(out, bom, items)
        write_text_atomic(plan_f, json.dumps(items, indent=2))
    write_notice(out, items)
    rec.close()
    MG.write_stamp(out, ["plan", "librarian_state"])
    LK.write_lock(out, items, state, bom, libs, sources, cache, providers, gen_step, rules)
    RC.write_report(checks, out / "release_check", plan_f)
    write_review(review_rows(items), out, bom, items)
    TI.record(out, "release_check", t_check, held=sum(i.get("status") == "held" for i in items))
    return items


DECISIONS = ("allow", "approvals", "duplicate_of")    # what people decide on a plan item: a re-run keeps it


def _decisions_lock(plan_f):
    """The plan lock every decision recorder takes (approvals.plan_lock_dir: <ws>/plan.lock for a workspace plan,
    else plan.lock beside plan.json) while the run settles and writes its plan."""
    from .approvals import plan_lock_dir
    from .fsutil import plan_lock
    return plan_lock(plan_lock_dir(plan_f), wait=True)


def _fresh_decisions(old, plan_f):
    """old (the plan as the run started, by name) with each part's decisions as plan.json has them now: a reject,
    approval, release-anyway or hold-again recorded during the run wins over the copy read at its start."""
    try:
        now = {i["name"]: i for i in json.loads(plan_f.read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError, KeyError):
        return old
    out = dict(old)
    for n, it in now.items():
        if n in out and isinstance(it, dict):
            out[n] = {**{k: v for k, v in out[n].items() if k not in DECISIONS}, **{k: it[k] for k in DECISIONS if k in it}}
    return out


def keep_decisions(items, plan_f):
    """In place: each plan item's decisions as plan.json has them now (a step that read the plan long ago, such as a
    datasheet batch, must not write back the old ones). Call under _decisions_lock(plan_f). -> the items whose
    decisions changed."""
    by = {i["name"]: i for i in items if isinstance(i, dict) and i.get("name")}
    changed = []
    for n, fresh in _fresh_decisions(dict(by), plan_f).items():
        it = by[n]
        was = {k: it.get(k) for k in DECISIONS}
        for k in DECISIONS:
            if k in fresh:
                it[k] = fresh[k]
            else:
                it.pop(k, None)
        if was != {k: it.get(k) for k in DECISIONS}:
            changed.append(it)
    return changed


def save_plan(plan_f, items, rules=None, keep=None):
    """Write a librarian plan that a step read earlier (change control's `ecadlib part approve`, a publisher's settle,
    `ecadlib style apply`) while other front ends may record decisions into it (the web UI's Approvals, `ecadlib
    approve`, release anyway): under the plan lock, each part's decisions are taken as plan.json has them now, and a
    part whose decisions changed meanwhile gets the release check again, so a reject recorded meanwhile leaves it
    not ready. keep(item): which items go into the file (default all). Written atomically."""
    from . import release_check as RC
    plan_f = Path(plan_f)
    with _decisions_lock(plan_f):
        changed = keep_decisions(items, plan_f)
        if changed:
            RC.apply(changed, plan_f.parent, rules=rules)
        write_text_atomic(plan_f, json.dumps([i for i in items if keep is None or keep(i)], indent=2))
    return changed


def main(argv=None):
    ap = argparse.ArgumentParser(description="BOM -> library: triage, fill missing symbols/footprints, Altium models, plan, release check")
    ap.add_argument("bom")
    ap.add_argument("--lib", action="append", default=[], help="local KiCad library dir (repeatable)")
    ap.add_argument("-o", "--out", help="plan folder (default: <[setup] workspace>/librarian/<BOM name> after "
                    "`ecadlib init`, else out/librarian, or out/librarian-<BOM name> when that holds another BOM's)")
    ap.add_argument("--sources", help="order of sources to try (default: the rules' [sources] order, else " +
                    ",".join(RU.DEFAULT_SOURCES) + ")")
    ap.add_argument("--refresh", nargs="*", metavar="PART", help="redo finished parts: all, or the named ones")
    ap.add_argument("--refresh-index", action="store_true", help="rebuild the KiCad library name index")
    ap.add_argument("--allow", action="append", default=[], metavar="PART", help="release PART despite its release-check failures")
    ap.add_argument("--providers", help="triage providers in order (default: [providers] order, else nexar,digikey,mouser,jlcpcb_search,lcsc_search,easyeda)")
    ap.add_argument("--offline", action="store_true", help="use the HTTP cache only")
    from .firstrun import default_cache    # <workspace>/http_cache when a workspace is set up
    ap.add_argument("--cache", default=default_cache())
    ap.add_argument("--rate", type=float, default=0.5, help="min seconds between requests per host")
    ap.add_argument("--box", action="store_true", help="extruded 3D box instead of a generated STEP when there is no KiCad model")
    ap.add_argument("--user", help="who gives the --allow (default: $ECADLIB_USER, then git config user.name/email)")
    ap.add_argument("--reason", help="why you release the --allow parts anyway (asked for in a terminal when left out); "
                                     "recorded with your name in the library's ledger")
    ap.add_argument("--rules", help="library rules file (default: ecadlib.toml found from -o or here; see `ecadlib init`)")
    ap.add_argument("--datasheet-batch", action="store_true",
                    help="read every datasheet still needed as one Message Batch (half price; waits for it, see --datasheet-no-wait)")
    ap.add_argument("--datasheet-no-wait", action="store_true", help="submit the batch and finish; re-run to collect it")
    ap.add_argument("--read-with-assistant", action="store_true",
                    help="send nothing to any AI service: write each datasheet read's pages to <out>/datasheet/assistant/ "
                         "for your own assistant to answer (answer.json), then run again ([datasheet] reader = \"assistant\")")
    ap.add_argument("--json", action="store_true", help='print {"plan", "review", "parts", "ready", "held", "blockers"} instead of the log')
    a = ap.parse_args(argv)
    from . import firstrun as FR
    given_out = bool(a.out)
    a.out = a.out or FR.default_out("librarian", a.bom, note=lambda m: print(m, file=sys.stderr))
    other = _plan_bom(a.out)                  # the folder holds another BOM's plan: say so before it is replaced
    if other and other != Path(a.bom).name and not a.json:
        print(f"note: {a.out} holds the plan for {other}; it is replaced by {Path(a.bom).name}'s "
              f"(give each BOM its own -o folder to keep both)", file=sys.stderr)
    rules = RU.load(a.rules, start=FR.rules_start(a.out, given_out))
    if a.read_with_assistant:
        if a.datasheet_batch:
            print("ecadlib librarian: --read-with-assistant sends nothing, so there is no batch: drop --datasheet-batch",
                  file=sys.stderr)
            return 2
        rules = dict(rules or {}, datasheet=dict((rules or {}).get("datasheet") or {}, reader="assistant"))
    reader = None
    if a.datasheet_batch:
        reader = D.Reader(a.out, a.cache, None, rules, CachedHTTP(a.cache, min_interval=a.rate, offline=a.offline, timeout=60),
                          batch=True, wait=not a.datasheet_no_wait)
    from . import term as TM
    t = TM.Term()
    loud = (lambda *x, **k: None) if a.json or t.quiet else print
    # on a terminal the per-step log is -v detail (the live progress line and the table below say it); piped, as before
    log = loud if (t.verbose or not t.styled) else (lambda m="", *x, **k: print(m) if str(m).startswith(("  BOM:", "  finding")) else None)
    prog = TM.Progress(t.err, 0, "parts") if t.styled and not a.json else None   # piped: the plain log lines
    reason = RC.ask_reason(a.reason, a.allow) if a.allow else ""
    if a.allow and not reason:                           # review 2026-11-23 (2.4): who, when and why, or no release
        print("ecadlib librarian: --allow needs your reason: add --reason \"why these parts may go out despite the "
              "check\" (it is recorded with your name in the library's ledger)", file=sys.stderr)
        return 2
    try:
        items = run(a.bom, a.lib, a.out, [s for s in a.sources.split(",") if s] if a.sources else None, a.refresh,
                    a.refresh_index, a.allow, a.offline, a.cache, a.rate, a.providers, gen_step=not a.box, rules=rules,
                    user=a.user, http=reader.http if reader else None, reader=reader,
                    log=log, progress=prog, reason=reason)
    except ValueError as e:                              # unreadable / headerless BOM, unknown --sources
        from .firstrun import bom_hint
        print(f"ecadlib librarian: {e}" + bom_hint(e), file=sys.stderr)
        return 2
    if prog is not None:                                 # the live line ends here: what follows starts on its own line
        prog.t.clear_live()
    if D.settings(rules).get("reader") == "assistant" and not a.json:   # said on every terminal (the log may be quiet)
        from . import ds_assistant as DA
        wait = DA.waiting(DA.root(a.out))
        if wait:
            print(f"{len(wait)} datasheet read(s) wait for your assistant: see {DA.root(a.out) / DA.README}, "
                  "then run this command again", file=sys.stderr)
    held = sum(i["status"] != "ready" for i in items)
    why = FR.blockers(review_rows(items), rules, a.offline) + FR.search_down(items, a.out, a.offline) \
        + FR.number_in_value(items, a.bom, rules)
    if a.json:
        print(json.dumps({"plan": str(Path(a.out) / "plan.json"), "review": str(Path(a.out) / "review.md"), "parts": len(items),
                          "ready": len(items) - held, "held": held, "blockers": [{"message": m, "fix": f} for m, f in why]}))
        return 2 if held else 0
    print_result(items, Path(a.out), why, t, tool=(rules.get("setup") or {}).get("tool") if isinstance(rules, dict) else None)
    return 2 if held else 0


def _plan_bom(out):
    """The file name of the BOM whose plan is in `out` (library.lock.json), or None."""
    try:
        return Path(str(json.loads((Path(out) / "library.lock.json").read_text(encoding="utf-8"))["bom"]["file"])).name
    except (OSError, ValueError, KeyError, TypeError):
        return None


def print_result(items, out, why=(), t=None, tool=None):
    """The terminal ending of a librarian run: a row per part on a terminal (status, name, the reason in plain
    words), then notes, the counts, what was written and the next commands."""
    from . import messages as M, term as TM
    t = t or TM.Term()
    if t.styled or t.verbose:
        rows = []
        for it in items:
            why_ = M.explain_all(it.get("hold_reasons") or [], it) if it.get("status") == "held" else []
            src = it.get("source") or {}
            rows.append([t.status(it.get("status") or "", M.status_word(it.get("status"))), it["name"],
                         why_[0]["text"] if why_ else t.dim(f"{src.get('symbol') or '-'} / {src.get('footprint') or '-'}")])
        t.table(rows)
    held = [i["name"] for i in items if i.get("status") == "held"]
    changed = [i["name"] for i in items if (i.get("change") or {}).get("state") == "held"]
    plan = out / "plan.json"
    from .cliutil import shell_word as q             # a folder with a space stays one word when pasted
    nxt = []
    if held:
        nxt.append((f"ecadlib review {q(plan)}", "go through the held parts one by one"))
    if changed:
        nxt.append((f"ecadlib part status {q(plan)}", "changes to released parts, held until a person approves them"))
    # one KiCad library / Altium folder per plan, named after it: a second BOM's export never replaces the first one's
    ws = out.parent.parent if out.parent.name == "librarian" else Path(".")
    if tool in (None, "", "kicad", "both"):
        nxt.append((f"ecadlib kicad-export {q(plan)} -o {q(ws / 'kicad' / out.name)} --name {q(out.name)}", "write the KiCad library"))
    if tool in (None, "", "altium", "both"):
        nxt.append((f"ecadlib altium-pkg {q(plan)} --out {q(ws / 'altium_pkg' / out.name)}",
                    "the Altium hand-off folder (.LibPkg, DbLib)"))
    t.summary(f"{M.plural(len(items), 'part')}: {M.counts(i.get('status') for i in items)}"
              + (f"  (held: {', '.join(held[:5])}{' ...' if len(held) > 5 else ''})" if held else "")
              + (f"; {M.plural(len(changed), 'change')} to released parts held, the released version is kept "
                 f"({', '.join(changed[:5])}{' ...' if len(changed) > 5 else ''})" if changed else ""),
              written=[(str(plan), "library plan"), (str(out / "review.md"), "review: what to check, part by part"),
                       (str(out / "models") + "/", "Altium symbol and footprint files" + (
                           ", held parts' too: hand on the plan, not this folder" if held else ""))],
              next=nxt, notes=[(m, f) for m, f in why])


if __name__ == "__main__":
    sys.exit(main())
