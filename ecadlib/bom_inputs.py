"""More BOM inputs for bom_triage.read_bom: KiCad schematics and netlists, and .xlsx without openpyxl.

    read_kicad_sch(path)   .kicad_sch (KiCad 6-9), following hierarchical sheets (a sheet used twice counts twice)
    read_kicad_netlist(p)  KiCad netlist / BOM export: XML (`kicad-cli sch export netlist --format kicadxml`,
                           `sch export python-bom`, Eeschema's "Generate BOM" intermediate file) or S-expression (.net)
    xlsx_sheets(path)      every sheet of an .xlsx as rows of text, using only zipfile + ElementTree

Each reader returns (lines, mapping) in the shape read_bom returns for a CSV: one line per group of identical parts
({"designator": "R1, R2", "qty": "2", "value": ..., "footprint": ..., "mpn": ..., "manufacturer": ..., "dnp": bool,
"libref": the symbol, "cells": {field: text} of the fields no BOM field reads}), mapping = {field: the KiCad field it
came from}. Custom fields (MPN, "Mfr Part #", LCSC, ...) are matched with bom_triage.map_headers and the rules' [bom]
columns, exactly like CSV headers; read_bom then puts the lines through the checks a CSV's rows get. Like KiCad's own
BOM, power symbols (#PWR, #FLG) and symbols marked "exclude from BOM" are left out; "Do not populate" becomes dnp."""
import re, sys, zipfile
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET

from . import sexpr
from .fsutil import network_path

STD = {"Reference": "designator", "Value": "value", "Footprint": "footprint", "Datasheet": "datasheet",
       "Description": "description"}
SKIP_FIELD = re.compile(r"(ki_.*|Sim\..*|Spice_.*|Sheetname|Sheetfile|Sheet name|Sheet file|exclude_from_.*)", re.I)
MAX_SHEETS = 2000


def _natkey(ref):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", ref)]


def field_map(names, columns, std=tuple(STD), skip=("qty", "designator", "value", "footprint", "datasheet", "libref")):
    """{field: [KiCad field or Altium parameter names]} for the custom fields, matched like CSV headers. Several names
    for one field (MPN on one sheet, "Mfr Part #" on another) are all kept: a part's value is the first one it has.
    The rules' [bom] columns (a name or a list of names) replace the guess for that field. std: the names the reader
    reads itself; skip: the fields it has from elsewhere (the symbol says its own name: libref)."""
    from .bom_triage import _norm, _supplier_pairs, map_headers
    custom = sorted({n for n in names if n not in std and not SKIP_FIELD.fullmatch(n)})
    fmap = {f: [h] for f, h in map_headers(custom).items() if f not in skip}
    taken = {h for hs in fmap.values() for h in hs}
    taken |= {custom[j] for j, _ in _supplier_pairs(custom)}   # 'Vendor' beside 'Vendor PN': a distributor, which
    for n in custom:                                           # map_headers([n]) alone can't tell; other names that
        for f, h in map_headers([n]).items():                  # on their own mean the same field
            if f in fmap and n not in taken:
                fmap[f].append(n)
                taken.add(n)
    if "description" in fmap and "Description" in names:      # KiCad's own Description (the library's text) backs up
        own = [n for n in fmap["description"] if re.search(r"\bdesc", _norm(n))]   # a house 'Desc' filled per part
        fmap["description"] = own + ["Description"] + [n for n in fmap["description"] if n not in own]   # and is
                                                               # backed up by a 'Notes' field, never replaced by it
    for f, want in (columns or {}).items():
        if f == "libref":
            continue
        wants = [want] if isinstance(want, str) else list(want)
        hit = [n for w in wants for n in custom + list(std) if _norm(n) == _norm(w)]
        if hit:
            fmap = {g: [x for x in hs if x not in hit] for g, hs in fmap.items()}
            fmap[f] = list(dict.fromkeys(hit))
    return {f: hs for f, hs in fmap.items() if hs}


def group(parts, columns=None, source="KiCad"):
    """parts: [{"ref", "fields": {name: value}, "dnp": bool, "libref": symbol name}] -> (lines, mapping), identical
    parts grouped. What a part says in a field no BOM field reads goes with its line (line["cells"], {field: text}),
    and tells two parts apart: bom_triage._reader_rows looks at it as at the unread columns of a CSV."""
    names = {n for p in parts for n in p["fields"]}
    custom = field_map(names, columns)
    fmap = {f: [k] for k, f in STD.items() if k in names or f in ("designator", "value")}
    fmap.update(custom)
    groups, warned = {}, {}
    for p in parts:
        ln = {f: next((v for v in (str(p["fields"].get(k, "")).strip() for k in ks) if v), "")
              for f, ks in fmap.items() if f != "designator"}
        read = {(k, ln[f]) for f, ks in fmap.items() if f in ln for k in ks}       # (a field's second name that says
        ln["cells"] = {k: v for k, v in sorted((k, str(v).strip()) for k, v in p["fields"].items())   # something else
                       if v not in ("", "~") and (k, v) not in read and k != "Reference"            # is not read)
                       and not SKIP_FIELD.fullmatch(k)}
        ln["libref"] = p.get("libref") or ""
        if ln.get("datasheet") == "~":
            ln["datasheet"] = ""
        from .bom_triage import dnp_cell, dnp_written, only_a_mark
        dnp = p["dnp"]
        house = "dnp" in ln or "fitted" in ln
        if house:                                              # a house "DNP" / "Fitted" field as well as KiCad's flag
            dnp = dnp or dnp_cell(ln.pop("dnp", "")) or dnp_cell(ln.pop("fitted", ""), "fitted")
            more = {k: str(p["fields"][k]) for f in ("dnp", "fitted") for k in fmap.get(f, ()) if not only_a_mark(p["fields"].get(k, ""))}
            if more:                                           # ('Mount: SMD', 'Fitted: the female one')
                ln["marks"] = more
        said = dnp_written(ln)                                 # Value 'DNP' / '10k DNF' (the KiCad 5/6 habit)
        if said and not dnp:
            dnp = True
            warned.setdefault((said, house), []).append(p["ref"])
        key = (tuple(sorted((k, str(v)) for k, v in ln.items())), dnp)
        groups.setdefault(key, (ln, dnp, []))[2].append(p["ref"])
    lines = []
    for ln, dnp, refs in groups.values():
        n = len(refs)                                  # 'R?' twice, or a duplicated R1, is two parts (other units of
                                                       # one part never get here)
        refs = sorted(dict.fromkeys(refs), key=_natkey)
        d = {"designator": ", ".join(refs), "qty": str(n)}
        d.update({k: v for k, v in ln.items() if v})
        d["dnp"] = dnp
        lines.append(d)
    if warned:
        from .bom_triage import warn_dnp_written
        for (said, house), refs in warned.items():
            warn_dnp_written(", ".join(sorted(dict.fromkeys(refs), key=_natkey)), said,
                             "the DNP field is not set" if house else f"the {source} DNP flag is not set")
    lines.sort(key=lambda d: _natkey(d["designator"].split(",")[0]))
    mapping = {f: " | ".join(ks) for f, ks in fmap.items()}
    if not lines:
        raise ValueError(f"no parts found in the {source} file (only power symbols or parts excluded from the BOM)")
    mapping["qty"] = "(count of references)"
    if any("libref" in d for d in lines):
        mapping.setdefault("libref", "(library symbol)")
    if "dnp" not in mapping:
        mapping["dnp"] = "Do not populate (KiCad flag)"
    return lines, mapping


# ------------------------------------------------------------------ .kicad_sch
def _lib_id(lib, part):
    """A symbol's name as the schematic writes it, 'Device:R'; always with a library, so that it is never taken for a
    part number (bom_triage.part_numbers)."""
    return f"{lib or 'no-library'}:{part}" if part else ""


def _val(node, head, default=None):
    n = sexpr.first(node, head)
    return n[1] if n and len(n) > 1 and isinstance(n[1], str) else default    # '(ref (x))' is not a reference


def _props(node):
    return {p[1]: p[2] for p in sexpr.find(node, "property")
            if len(p) > 2 and isinstance(p[1], str) and isinstance(p[2], str)}


def _readable(what):
    """A decorator: a malformed file (a list where a string belongs, a missing node) is a clear ValueError naming the
    file, not an internal TypeError / AttributeError."""
    def wrap(fn):
        def run(path, *a, **k):
            try:
                return fn(path, *a, **k)
            except (TypeError, AttributeError, IndexError, KeyError) as e:
                raise ValueError(f"{Path(path).name}: not a readable {what} ({type(e).__name__}: {e})") from None
        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        return run
    return wrap


def _load_sch(path):
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")     # -sig: a file saved with a BOM mark
    if text.lstrip().startswith("EESchema Schematic File"):
        raise ValueError(f"{Path(path).name}: a KiCad 5 schematic (.sch); open it in KiCad 6 or later and save it, "
                         "or export a BOM / netlist from KiCad")
    try:
        tree = sexpr.parse(text)
    except ValueError as e:
        raise ValueError(f"{Path(path).name}: not a readable KiCad schematic ({e})") from e
    if not isinstance(tree, list) or not tree or tree[0] != "kicad_sch":
        raise ValueError(f"{Path(path).name}: not a KiCad schematic (no kicad_sch header)")
    return tree


@_readable("KiCad schematic")
def read_kicad_sch(path, columns=None, root=None):
    """BOM lines from a KiCad 6+ schematic and all its sub-sheets. root: sub-sheets must be inside this folder (the
    web UI / MCP server pass their workspace, so an uploaded schematic can't read files elsewhere on the server);
    None reads them wherever the schematic says."""
    path = Path(path)
    fence = Path(root).resolve() if root is not None else None
    root = _load_sch(path)
    root_uuid = _val(root, "uuid", "")
    legacy = {}                                                # KiCad 6: (symbol_instances (path "/sheet/sym" (reference ..)))
    for p in sexpr.find(sexpr.first(root, "symbol_instances") or [], "path"):
        legacy[tuple(x for x in str(p[1]).split("/") if x)] = {"reference": _val(p, "reference"), "unit": _val(p, "unit"),
                                                                "value": _val(p, "value"), "footprint": _val(p, "footprint")}
    parts, seen_refs, units, cache, count, dups = [], {}, {}, {}, [0], set()

    def instance_ref(sym, sheet_path):
        props = _props(sym)
        for proj in sexpr.find(sexpr.first(sym, "instances") or [], "project"):    # KiCad 7+: per sheet path
            for p in sexpr.find(proj, "path"):
                parts_ = [x for x in str(p[1]).split("/") if x]
                if parts_ and parts_[0] == root_uuid:
                    parts_ = parts_[1:]
                if tuple(parts_) == sheet_path:
                    return _val(p, "reference") or props.get("Reference", ""), {}
        old = legacy.get(sheet_path + (_val(sym, "uuid", ""),))
        if old:
            return old["reference"] or props.get("Reference", ""), {k: old[k] for k in ("value", "footprint") if old.get(k)}
        return props.get("Reference", ""), {}

    def walk(file, sheet_path, chain):
        count[0] += 1
        if count[0] > MAX_SHEETS:
            raise ValueError(f"{path.name}: more than {MAX_SHEETS} sheet instances; is the hierarchy recursive?")
        rf = file.resolve()
        if rf in chain:
            raise ValueError(f"{path.name}: sheet {file.name} includes itself (recursive hierarchy)")
        if rf not in cache:
            cache[rf] = root if rf == path.resolve() else _load_sch(file)
        tree = cache[rf]
        for sym in sexpr.find(tree, "symbol"):
            if _val(sym, "in_bom", "yes") == "no" or _val(sym, "exclude_from_bom", "no") == "yes":
                continue
            ref, over = instance_ref(sym, sheet_path)
            if not ref or ref.startswith("#"):                 # power symbols and flags
                continue
            if ref.endswith("?"):                              # unannotated: every symbol is its own part (two 'R?'
                if str(_val(sym, "unit", "1")) != "1":         # are two resistors); only units 2.. of a multi-unit
                    continue                                   # part are left out, they belong to its unit 1
                key = (ref, sheet_path, _val(sym, "uuid", "") or id(sym))
            else:
                key = ref
            lib, unit = _val(sym, "lib_id", ""), str(_val(sym, "unit", "1"))
            fields = _props(sym)
            fields.update({"Value" if k == "value" else "Footprint": v for k, v in over.items()})
            fields.pop("Reference", None)
            dnp = _val(sym, "dnp", "no") == "yes"
            if key in seen_refs and lib == units[key][0] and unit not in units[key][1]:
                units[key][1].add(unit)                        # another unit of a multi-unit part: one part, whose
                p = seen_refs[key]                             # fields may be filled on any unit (as KiCad's BOM does)
                for k, v in fields.items():
                    if str(v).strip() and not str(p["fields"].get(k, "")).strip():
                        p["fields"][k] = v
                p["dnp"] = p["dnp"] or dnp
                continue
            if key in seen_refs:                               # another symbol, or the same unit again: a second part
                dups.add(ref)
                key = (key, len(parts))
            units[key] = (lib, {unit})
            seen_refs[key] = part = {"ref": ref, "fields": fields, "dnp": dnp, "sheet": "/".join(sheet_path),
                                           "libref": _lib_id(*lib.rpartition(":")[::2])}
            parts.append(part)
        for sh in sexpr.find(tree, "sheet"):
            props = _props(sh)
            sub = props.get("Sheetfile") or props.get("Sheet file")
            if not sub:
                continue
            from .altium_project import _find_file
            if network_path(sub, file.parent.absolute()):
                raise ValueError(f"{path.name}: sub-sheet {sub!r} (sheet {props.get('Sheetname', '?')!r}) is on a network "
                                 f"path, which a schematic may not choose: not opened; copy it next to {file.name} and "
                                 f"set the sheet's file to {PureWindowsPath(sub).name!r}")
            target = (file.parent / sub)
            if not target.is_file():                           # drawn on Windows / macOS: the case may differ
                target = _find_file(file.parent, sub) or target
            outside = fence is not None and fence != target.resolve() and fence not in target.resolve().parents
            if outside or not target.is_file():                # one message for both: no file-existence oracle
                raise ValueError(f"{path.name}: sub-sheet {sub!r} (sheet {props.get('Sheetname', '?')!r}) not found next to {file.name}")
            walk(target, sheet_path + (_val(sh, "uuid", ""),), chain | {rf})

    walk(path, (), frozenset())
    if dups:
        print(f"  warning: {path.name}: reference(s) {', '.join(sorted(dups, key=_natkey)[:5])} used by more than one "
              "symbol; each is counted as its own part: annotate the schematic", file=sys.stderr)
    unannotated = sorted({p["ref"] for p in parts if p["ref"].endswith("?")})
    if unannotated:
        print(f"  warning: {path.name}: unannotated references ({', '.join(unannotated[:5])}); annotate the schematic "
              "for a reliable BOM", file=sys.stderr)
    return group(parts, columns, "KiCad schematic")


# ------------------------------------------------------------------ KiCad netlist (XML or S-expression)
def _xml_root(data, name):
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise ValueError(f"{name}: XML with a DOCTYPE/ENTITY is not accepted (KiCad never writes one)")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError(f"{name}: not readable XML ({e})") from e


@_readable("KiCad netlist")
def read_kicad_netlist(path, columns=None):
    path = Path(path)
    data = path.read_bytes()
    if data[:3] == b"\xef\xbb\xbf":                       # UTF-8 byte-order mark
        data = data[3:]
    if data.lstrip()[:1] == b"(":
        return _read_net_sexpr(path, data.decode("utf-8", errors="replace"), columns)
    root = _xml_root(data, path.name)
    if root.tag != "export" or root.find("components") is None:
        raise ValueError(f"{path.name}: not a KiCad netlist / BOM XML (expected <export><components>)")
    parts = []
    for c in root.find("components").findall("comp"):
        props = {p.get("name"): p.get("value", "") for p in c.findall("property")}
        if "exclude_from_bom" in props:
            continue
        ref = c.get("ref", "")
        if not ref or ref.startswith("#"):
            continue
        fields = {"Value": c.findtext("value", ""), "Footprint": c.findtext("footprint", ""),
                  "Datasheet": c.findtext("datasheet", "")}
        lib = c.find("libsource")
        desc = c.findtext("description") or props.get("ki_description") or (lib.get("description", "") if lib is not None else "")
        if desc:
            fields["Description"] = desc
        for f in c.findall("fields/field"):
            fields.setdefault(f.get("name", ""), (f.text or "").strip())
            if f.get("name") in ("Value", "Footprint", "Datasheet", "Description") and (f.text or "").strip():
                fields[f.get("name")] = f.text.strip()
        parts.append({"ref": ref, "fields": fields, "dnp": "dnp" in props,
                      "libref": _lib_id(*(lib.get(k, "") for k in ("lib", "part"))) if lib is not None else ""})
    return group(parts, columns, "KiCad netlist")


def _read_net_sexpr(path, text, columns):
    try:
        tree = sexpr.parse(text)
    except ValueError as e:
        raise ValueError(f"{path.name}: not a readable KiCad netlist ({e})") from e
    if not tree or tree[0] != "export":
        raise ValueError(f"{path.name}: not a KiCad netlist (expected (export ...))")
    parts = []
    for c in sexpr.find(sexpr.first(tree, "components") or [], "comp"):
        props = {_val(p, "name"): _val(p, "value", "") for p in sexpr.find(c, "property")}
        ref = _val(c, "ref", "")
        if "exclude_from_bom" in props or not ref or ref.startswith("#"):
            continue
        fields = {"Value": _val(c, "value", ""), "Footprint": _val(c, "footprint", ""), "Datasheet": _val(c, "datasheet", "")}
        lib = sexpr.first(c, "libsource") or []
        desc = _val(c, "description") or props.get("ki_description") or _val(lib, "description")
        if desc:
            fields["Description"] = desc
        for f in sexpr.find(sexpr.first(c, "fields") or [], "field"):
            name = _val(f, "name", "")
            v = next((x for x in f[1:] if not isinstance(x, list)), "")
            fields.setdefault(name, str(v).strip())
            if name in ("Value", "Footprint", "Datasheet", "Description") and str(v).strip():
                fields[name] = str(v).strip()                  # (what a person filled in, over the symbol library's text)
        parts.append({"ref": ref, "fields": fields, "dnp": "dnp" in props,
                      "libref": _lib_id(_val(lib, "lib", ""), _val(lib, "part", ""))})
    return group(parts, columns, "KiCad netlist")


def is_kicad_netlist(path):
    """True for a KiCad XML / S-expression netlist or BOM intermediate file (by content, not just the name)."""
    try:
        head = Path(path).read_bytes()[:2048]
    except OSError:
        return False
    if head[:3] == b"\xef\xbb\xbf":
        head = head[3:]
    return bool(re.search(rb"^\s*(<\?xml[^>]*>\s*)?(<!doctype[^\[>]*(\[.*?\])?\s*>\s*)?<export\b", head, re.I | re.S)
                or re.match(rb"\s*\(export\s", head))     # a DOCTYPE one too: _xml_root refuses it by name


def is_kicad5_sch(path):
    """True for a KiCad 5 .sch (read_kicad_sch says to save it in KiCad 6+, rather than the CSV reader's header error)."""
    try:
        return Path(path).read_bytes()[:64].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"EESchema Schematic File")
    except OSError:
        return False


# ------------------------------------------------------------------ .xlsx without openpyxl
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
MAX_CELLS = 2_000_000


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]*", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def xlsx_hidden(path):
    """{sheet name: None for a hidden sheet, else the set of hidden column indexes (0 = A)} of an .xlsx."""
    from .bom_triage import MAX_UNZIPPED
    out = {}
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            return out                                         # xlsx_sheets / pandas refuse it with the message
        names = set(z.namelist())
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in _xml_root(z.read("xl/_rels/workbook.xml.rels"), "rels").findall("rel:Relationship", NS):
                t = r.get("Target", "")
                rels[r.get("Id")] = t.lstrip("/") if t.startswith("/") else "xl/" + t
        for i, s in enumerate(_xml_root(z.read("xl/workbook.xml"), "workbook").findall("m:sheets/m:sheet", NS)):
            name = s.get("name", f"Sheet{i + 1}")
            if s.get("state") in ("hidden", "veryHidden"):
                out[name] = None
                continue
            target = rels.get(s.get(f"{{{NS['r']}}}id"), f"xl/worksheets/sheet{i + 1}.xml")
            cols = set()
            if target in names:
                for c in _xml_root(z.read(target), target).findall("m:cols/m:col", NS):
                    if c.get("hidden") in ("1", "true"):
                        cols.update(range(int(c.get("min", 1)) - 1, min(int(c.get("max", 1)), 16384)))
            out[name] = cols
    return out


def xls_read(path, shown=False):
    """An old binary Excel workbook (.xls, Excel 97-2003) through xlrd (BSD-3; .xlsx needs no xlrd):
    ({sheet name: rows of cell values}, hidden as xlsx_hidden gives it, merged as xlsx_merged gives it). Values are
    None (empty / error cell), str, float, bool or datetime, as pandas would give them. ImportError when xlrd is not
    installed; ValueError for a file xlrd can't read (truncated, encrypted, not a workbook).
    shown=True (read_bom): a number whose cell format shows something else than the number (0.0"k": 4.7k) comes as
    text, the number and what is shown (shown_cell)."""
    import os
    import xlrd                                                # ImportError: the caller says what to install
    with open(os.devnull, "w") as log:                         # xlrd prints its warnings; stdout is MCP's JSON-RPC
        try:                                                   # ragged_rows: a stray cell at IV65536 is one cell,
            try:                                               # not 16 million padded ones
                wb = xlrd.open_workbook(str(path), formatting_info=True, ragged_rows=True, logfile=log)
            except Exception:                                  # formatting records xlrd is strict about (files from
                wb = xlrd.open_workbook(str(path), ragged_rows=True, logfile=log)   # other writers): no hidden / merged
        except Exception as e:                                 # xlrd / compdoc / struct errors on a broken file
            if _password_protected(path, e):
                raise ValueError(f"{path}: the workbook is password-protected; open it in Excel, remove the password "
                                 "(File > Info > Protect Workbook), save it and try again") from e
            raise ValueError(f"{path}: not a readable Excel workbook ({type(e).__name__}: {e})") from e
    sheets, hidden, merged = {}, {}, {}
    try:
        for sh in wb.sheets():
            if sh.visibility:                                  # 1 hidden, 2 very hidden
                hidden[sh.name] = None
            else:
                hidden[sh.name] = {c for c, info in (sh.colinfo_map or {}).items() if info.hidden}
            spans = sorted((r0, c0, r1 - 1, c1 - 1) for r0, r1, c0, c1 in (sh.merged_cells or ()))   # xlrd: ends exclusive
            if spans:
                merged[sh.name] = spans
            sheets[sh.name] = [[_xls_value(t, v, wb.datemode, _xls_format(wb, sh, r, c) if shown else None)
                                for c, (t, v) in enumerate(zip(sh.row_types(r), sh.row_values(r)))]
                               for r in range(sh.nrows)]          # each row only as long as its last cell
    except Exception as e:
        raise ValueError(f"{path}: not a readable Excel workbook ({type(e).__name__}: {e})") from e
    return sheets, hidden, merged


def _xls_format(wb, sh, r, c):
    """The number format string of an .xls cell ('0.0"k"'), or None when the workbook was opened without its
    formatting records (the fallback open: nothing is known about the cell's format)."""
    try:
        if not wb.formatting_info or sh.cell_type(r, c) != 2:      # 2: XL_CELL_NUMBER
            return None
        return wb.format_map[wb.xf_list[sh.cell_xf_index(r, c)].format_key].format_str
    except Exception:
        return None


def xlsx_number_formats(path):
    """{sheet name: {(row, column): (number, shown_cell text)}} (0-based) for the numeric cells of an .xlsx whose number
    format shows something else than the stored number (format_number); {} when no style of the workbook can do that, or openpyxl
    is missing. Read in a second pass only when xl/styles.xml has such a format, so an ordinary workbook costs one
    look at its styles."""
    try:
        with zipfile.ZipFile(path) as z:
            styles = z.read("xl/styles.xml") if "xl/styles.xml" in z.namelist() else b""
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError):
        return {}
    import html
    codes = [html.unescape(c.decode("utf-8", "replace")) for c in re.findall(rb'formatCode="([^"]*)"', styles)]
    probes = (4.7, 603.0, 40000000.0, 0.01, 0.0, -1.0)       # (round 2: the regex here asked for two backslashes
    if not re.search(rb'numFmtId="(?:9|10|11)"', styles) and \
            not any(format_number(x, c) is not None for c in codes for x in probes):   # where the file holds one: 0.0\k)
        return {}
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
    except Exception:
        return {}
    out = {}
    for ws in wb.worksheets:
        got = {}
        for (r, c), cell in getattr(ws, "_cells", {}).items():
            v = cell.value
            if isinstance(v, (int, float)) and not isinstance(v, bool) and not cell.is_date:
                shown = shown_cell(v, cell.number_format)
                if shown is not None:
                    got[(r - 1, c - 1)] = (v, shown)
        if got:
            out[ws.title] = got
    return out


def _password_protected(path, err):
    """An .xls encrypted by Excel (xlrd says so), or an .xlsx / .xls with a password to open: Excel saves those as an
    OLE file holding an 'EncryptedPackage' stream, so they look like an old .xls to the reader."""
    if "encrypted" in str(err).lower():
        return True
    try:
        import olefile
        with olefile.OleFileIO(str(path)) as ole:
            return ole.exists("EncryptedPackage")
    except Exception:
        return False


SHOWN = "\x1f"    # in a cell read with shown=True: '<the stored number>' SHOWN '<what the cell's format shows, or nothing>'


_FMT_CURRENCY = re.compile(r"\[\$[^\]]*\]|[$€£¥]|\b(?:USD|EUR|GBP|CNY|RMB|JPY|CHF)\b")
_FMT_COLOR = re.compile(r"\[(?:Black|Blue|Cyan|Green|Magenta|Red|White|Yellow|Color ?\d+)\]", re.I)
_FMT_PLAIN = frozenset(("general", "@", "0", "0.0", "0.00", "0.000", "#,##0", "#,##0.00"))
_FMT_BARE = "-+():!^&'~{}<>= "         # what Excel shows as typed without quotes
FMT_MAX = 255                          # Excel takes no longer number format; a longer one is not read (held)


def _fmt_tokens(sec):
    """One section of a number format as [(kind, text)], or None when a character in it is not understood (a letter
    or sign typed without quotes: 0.0µF, 0°, 0(k); a condition; a fraction's slash). Kinds: 'lit' (text shown: "k",
    \\k, a bare - + ( ) : ! space ...; '_x' shows a space, '*x' nothing), 'dig' (0 # ?), 'dot', 'comma', 'pct',
    'exp' (E+ / E-), 'gen' (General), 'frac' (a fraction's slash). One pass, no backtracking."""
    out, i, n = [], 0, len(sec)
    while i < n:
        c = sec[i]
        if c == '"':
            j = sec.find('"', i + 1)
            if j < 0:
                return None
            out.append(("lit", sec[i + 1:j]))
            i = j + 1
        elif c == "\\":
            if i + 1 >= n:
                return None
            out.append(("lit", sec[i + 1]))
            i += 2
        elif c == "_":
            out.append(("lit", " "))
            i += 2
        elif c == "*":
            i += 2
        elif c in "0#?":
            out.append(("dig", c))
            i += 1
        elif c == ".":
            out.append(("dot", c))
            i += 1
        elif c == ",":
            out.append(("comma", c))
            i += 1
        elif c == "%":
            out.append(("pct", c))
            i += 1
        elif c in "Ee" and sec[i + 1:i + 2] in ("+", "-"):
            out.append(("exp", sec[i + 1]))
            i += 2
        elif sec[i:i + 7].lower() == "general":
            out.append(("gen", ""))
            i += 7
        elif c in _FMT_BARE:
            out.append(("lit", c))
            i += 1
        elif c == "/":
            out.append(("frac", c))
            i += 1
        else:
            return None
    return out


def _fmt_sections(f):
    """A number format cut at the ';' that stand outside quotes."""
    out, cur, i, quoted = [], "", 0, False
    while i < len(f):
        c = f[i]
        if c == "\\" and not quoted:
            cur, i = cur + f[i:i + 2], i + 2
            continue
        if c == '"':
            quoted = not quoted
        if c == ";" and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    return out + [cur]


def format_number(v, fmt):
    """What Excel shows for the number v in a cell whose number format is fmt, when that differs in meaning from the
    bare number: -> None (show the number as it is stored: General, 0.00, #,##0, a currency, a fraction) or the
    text shown. Review 2026-12-06 (B3): a Value cell formatted 0.0"k" shows 4.7k and stores 4.7; the reader took 4.7
    and a 4.7 ohm resistor was released. Rendered: text before / after the digits (0.0"k" -> '4.7k', 0" nF" ->
    '100 nF', 0.0\\k -> '4.7k'), a percent format (0.01 -> '1%'), zero padding ('0000' on 603 -> '0603', "C"0000 ->
    'C0603', 000"R" on 47 -> '047R'), and Excel's exponent format (0.00E+00 on 40000000 -> '4.00E+07': read_bom
    reads that as any typed exponent Value). Thousands separators are left out (4,700k -> '4700k').
    '' (shown, but not known how; read_bom holds the line) for a format that shows text and that this does not
    render exactly as Excel does: sections by sign for a number that is not positive, a condition, thousands
    scaling, digits the format rounds away, a '?' digit, General with text on a number Excel would shorten, text
    between the digits, any character Excel takes unquoted that is none of 0 # ? . , (0.0µF, 0.0 Ω, 0°, 0(k)), and
    a format longer than Excel allows (FMT_MAX). Round 2 of the review: never a text other than what the sheet
    shows (zero padding beside text was dropped: "C"0000 on 603 gave C603)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not fmt:
        return None
    f = str(fmt).strip()
    if f.lower() in _FMT_PLAIN:
        return None
    unread = ""
    if len(f) > FMT_MAX:
        return unread
    bare = _FMT_CURRENCY.sub("", _FMT_COLOR.sub("", str(fmt)))
    sections = _fmt_sections(bare)
    toks = [_fmt_tokens(s) for s in sections[:3]]
    text = lambda ts: ts is None or any(k == "pct" or k == "lit" and re.search(r"[^\s\-+()]", t) for k, t in ts)
    # (a sign or brackets alone are how a format writes its negative numbers: '#,##0.00_);(#,##0.00)')
    core = lambda ts: "".join(t if k in ("dig", "dot", "comma") else "E" if k == "exp" else "G" if k == "gen" else ""
                              for k, t in ts or ())
    shows = any(text(ts) for ts in toks)
    special = any("E" in c or re.search(r",+(?:\.|$)", c) or c.replace(",", "").partition(".")[0].count("0") > 1
                  for c in map(core, toks))                # an exponent, thousands scaling, zero padding
    if not shows and not special:
        return None                                        # nothing but the number: as stored
    if any(k == "frac" for ts in toks for k, _ in ts or ()):
        return unread if shows else None                   # a fraction (# ?/?): as stored, as before
    if len(sections) > 1 and v <= 0 or v < 0 or toks[0] is None or shows and _FMT_CURRENCY.search(str(fmt)):
        return unread                                      # (a currency sign beside other text: '$4.7k' is no value)
    ts = toks[0]
    idx = [i for i, (k, _) in enumerate(ts) if k in ("dig", "dot", "comma", "exp", "gen")]
    if not idx or any(ts[i][0] in ("lit", "pct") for i in range(idx[0], idx[-1] + 1)):
        return unread                                      # no digits, or text between them (0"k"0)
    pre = "".join(t for _, t in ts[:idx[0]])
    post = "".join(t for _, t in ts[idx[-1] + 1:])
    c = core(ts)
    pct = sum(1 for k, _ in ts if k == "pct")
    if pct > 1:
        return unread
    x = v * 100 if pct else v
    if c == "G":
        whole = x == int(x) and abs(x) < 1e11
        num = str(int(x)) if whole else repr(float(x))
        if not whole and ("e" in num or len(num) > 11):    # Excel's General shortens these; 1e-07 is no '100n'
            return unread
    elif "G" in c:
        return unread
    elif "E" in c:
        m = re.fullmatch(r"0(?:\.(0+))?E0{2}", c)
        if shows or not m or ts[[k for k, _ in ts].index("exp")][1] != "+":
            return unread if shows else None               # another exponent format: the number as stored, as before
        return pre + f"{x:.{len(m.group(1) or '')}E}" + post
    else:
        if re.search(r",+(?:\.|$)", c) or c.count(".") > 1 or "?" in c:
            return unread                                  # thousands scaling (0.0,), a ? digit (a space when unused)
        ipart, _, frac = c.replace(",", "").partition(".")
        if not re.fullmatch(r"#*0*", ipart) or not re.fullmatch(r"0*#*", frac) or "." in c and not frac:
            return unread
        num = f"{x:.{len(frac)}f}"
        if abs(float(num) - x) > 1e-9 * max(abs(x), 1e-12):
            return unread if shows or ipart.count("0") > 1 else None   # the format rounds the stored number: 4.75
        whole, _, dec = num.partition(".")                             # shown as 4.8
        keep = frac.count("0")                             # '0.0##': at least one decimal, at most three
        dec = dec[:keep] + dec[keep:].rstrip("0")
        if frac and not dec:
            return unread                                  # '#.#' on 10 shows '10.'
        whole = "" if whole == "0" and "0" not in ipart else whole.zfill(ipart.count("0"))
        if not whole and not dec:
            return unread
        num = whole + ("." + dec if dec else "")
        if not shows and not (len(num) > 1 and num[0] == "0" and num[1] != "."):
            return None                                    # no text and no zero put before the number: as stored
    return pre + num + post


def shown_cell(v, fmt):
    """The cell text for a number whose format shows something else (read_bom: bom_triage._take_shown), or None."""
    shown = format_number(v, fmt)
    if shown is None:
        return None
    from .bom_triage import _plain_number
    return _plain_number(v) + SHOWN + shown


def _xls_value(t, v, datemode, fmt=None):
    import datetime
    import xlrd
    if t == xlrd.XL_CELL_TEXT:
        return v
    if t == xlrd.XL_CELL_NUMBER:
        shown = shown_cell(v, fmt) if fmt else None
        return v if shown is None else shown
    if t == xlrd.XL_CELL_BOOLEAN:
        return bool(v)
    if t == xlrd.XL_CELL_DATE:
        try:
            if 0 <= v < 1:                                     # a time of day only, as .xlsx gives it: 12:30:00
                return datetime.time(*xlrd.xldate.xldate_as_tuple(v, datemode)[3:])
            return xlrd.xldate.xldate_as_datetime(v, datemode)
        except Exception:                                      # out of range: keep the number
            return v
    return float("nan") if t == xlrd.XL_CELL_ERROR else None   # '#N/A', '#REF!': as pandas gives it for an .xlsx; empty, blank


def xls_hidden(path):
    """xlsx_hidden for an old .xls; {} when it can't be read."""
    try:
        return xls_read(path)[1]
    except (ImportError, ValueError):
        return {}


def xls_merged(path):
    """xlsx_merged for an old .xls; {} when it can't be read."""
    try:
        return xls_read(path)[2]
    except (ImportError, ValueError):
        return {}

def _rich_text(si):
    """The text of a shared / inline string (<si> or <is>): its <t>, or its rich-text runs' <r><t>. Not the phonetic
    readings (<rPh><t>: the furigana Japanese Excel keeps beside the text)."""
    if si is None:
        return ""
    text = "".join(t.text or "" for t in si.findall("m:t", NS) + si.findall("m:r/m:t", NS))   # one or the other
    return re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), text)   # Excel's escape for a
                                                                  # character XML can't hold: '_x0009_' is a tab


def _cell_rc(ref):
    """'C12' -> (11, 2), zero-based (row, column)."""
    m = re.fullmatch(r"\$?([A-Z]{1,3})\$?(\d+)", ref.strip().upper())
    if not m:
        raise ValueError(f"not a cell reference: {ref!r}")
    return int(m.group(2)) - 1, _col(m.group(1))


def xlsx_merged(path):
    """{sheet name: [(first row, first column, last row, last column)]} of an .xlsx's merged cells, zero-based (A1 is
    (0, 0)); only the first cell of a merge holds its text."""
    from .bom_triage import MAX_UNZIPPED
    out = {}
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            return out
        names = set(z.namelist())
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in _xml_root(z.read("xl/_rels/workbook.xml.rels"), "rels").findall("rel:Relationship", NS):
                t = r.get("Target", "")
                rels[r.get("Id")] = t.lstrip("/") if t.startswith("/") else "xl/" + t
        for i, s in enumerate(_xml_root(z.read("xl/workbook.xml"), "workbook").findall("m:sheets/m:sheet", NS)):
            target = rels.get(s.get(f"{{{NS['r']}}}id"), f"xl/worksheets/sheet{i + 1}.xml")
            if target not in names:
                continue
            spans = []
            for mc in _xml_root(z.read(target), target).findall("m:mergeCells/m:mergeCell", NS):
                a, _, b = mc.get("ref", "").partition(":")
                try:
                    (r0, c0), (r1, c1) = _cell_rc(a), _cell_rc(b or a)
                except ValueError:
                    continue
                spans.append((min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)))
            if spans:
                out[s.get("name", f"Sheet{i + 1}")] = spans
    return out


def xlsx_sheets(path, uncached=None, broken=None):
    """{sheet name: rows (lists of text)} read with the standard library only. Numbers come back as BOM text the
    way bom_triage writes them (1e-07 -> '100n', 3.0 -> '3'); dates stay as Excel serial numbers. A sheet whose
    grid would exceed MAX_CELLS is refused. uncached: a dict to fill with {sheet name: [cells holding a formula with no saved value]};
    broken: a set to fill with the sheets on which a formula failed ('#REF!')."""
    from .bom_triage import _plain_number, MAX_UNZIPPED
    path = Path(path)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ValueError(f"{path.name}: not a readable .xlsx workbook ({e})") from e
    with z:
        names = set(z.namelist())
        total = sum(i.file_size for i in z.infolist())
        if total > MAX_UNZIPPED:
            raise ValueError(f"{path.name}: the workbook unpacks to {total // 2**20} MB; a BOM is far smaller "
                             "(is this the right file?)")

        def xml(name):
            return _xml_root(z.read(name), f"{path.name}:{name}")

        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in xml("xl/sharedStrings.xml").findall("m:si", NS):
                shared.append(_rich_text(si))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in xml("xl/_rels/workbook.xml.rels").findall("rel:Relationship", NS):
                t = r.get("Target", "")
                rels[r.get("Id")] = t.lstrip("/") if t.startswith("/") else "xl/" + t
        out, cells = {}, 0
        for i, s in enumerate(xml("xl/workbook.xml").findall("m:sheets/m:sheet", NS)):
            target = rels.get(s.get(f"{{{NS['r']}}}id"), f"xl/worksheets/sheet{i + 1}.xml")
            if target not in names:
                continue
            rows, sheet = {}, s.get("name", f"Sheet{i + 1}")
            for row in xml(target).findall("m:sheetData/m:row", NS):
                r = int(row.get("r", len(rows) + 1)) - 1
                vals = {}
                for j, c in enumerate(row.findall("m:c", NS)):
                    if uncached is not None and c.find("m:f", NS) is not None and (c.find("m:v", NS) is None or (
                            not c.findtext("m:v", "", NS) and c.get("t") not in ("str", "inlineStr"))):   # '' is a
                                                                   # saved text result; a number is never empty
                        uncached.setdefault(sheet, []).append(c.get("r", "?"))
                    cells += 1
                    if cells > MAX_CELLS:
                        raise ValueError(f"{path.name}: more than {MAX_CELLS} cells; is this really a BOM?")
                    col = _col(c.get("r", "")) if c.get("r") else j
                    t, v = c.get("t", "n"), c.findtext("m:v", None, NS)
                    if t == "s" and v is not None:
                        text = shared[int(v)] if int(v) < len(shared) else ""
                    elif t == "inlineStr":
                        text = _rich_text(c.find("m:is", NS))
                    elif t == "b":
                        text = "TRUE" if v == "1" else "FALSE"
                    elif t in ("str", "e"):
                        text = v or ""
                        if t == "e" and broken is not None:
                            broken.add(sheet)
                    elif v is not None:
                        try:
                            text = _plain_number(v)
                        except ValueError:
                            text = v
                    else:
                        text = ""
                    vals[col] = text
                if vals:
                    rows[r] = vals
            if not rows:
                out[sheet] = []
                continue
            width = max(max(v) for v in rows.values()) + 1
            if (max(rows) + 1) * width > MAX_CELLS:            # one cell at XFD1048576 is a 17-billion-cell grid
                raise ValueError(f"{path.name}: sheet {sheet!r} spans {max(rows) + 1} rows x {width} columns; "
                                 "is this really a BOM?")
            out[sheet] = [[rows.get(r, {}).get(c, "") for c in range(width)] for r in range(max(rows) + 1)]
        return out
