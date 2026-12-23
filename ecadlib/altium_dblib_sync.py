"""Altium without 365: sync a librarian / altium365 plan.json into a Database Library (.DbLib) or an
SVN Database Library (.SVNDbLib) folder.

    python -m ecadlib.altium_dblib_sync out/librarian/plan.json --to D:/libs/ecadlib [--svn] [--prune]
        [--name ecadlib] [--win-dir C:\\libs\\ecadlib] [--svn-url URL] [--commit [-m MSG]] [--dry-run] [-o report.json]
    ecadlib dblib-sync ...                                              (same options)

Folder layout (one entry per model file, the altium_lib / altium365 convention):
    <to>/<name>.DbLib | <name>.SVNDbLib     INI file Altium opens (Excel connection, field maps, tables)
    <to>/<file>.xlsx                        parts table: one sheet per category (Capacitors, ICs, ...), all text
    <to>/<file>.csv                         the same rows flat (Table column first), for diffs and review only
                                            (<file> = <name> in ASCII, see data_file_name: Bibliothèque -> Bibliotheque)
    <to>/SchLib/<Library Ref>.SchLib        symbol per file;  [Library Path]   = SchLib\\<Library Ref>.SchLib
    <to>/PcbLib/<Footprint Ref>.PcbLib      footprint per file; [Footprint Path] = PcbLib\\<Footprint Ref>.PcbLib
    <to>/ecadlib_sync.json                  which rows and files this tool manages (only those are --prune-able)

Per plan item, like `altium365 push`: `held` items (release_check) are left exactly as they are; items without
both models are `skipped`; a `ready` item is checked again here (release_check.publish_problems) and is `held` when
its files fail the check; otherwise the row is `added`, `updated` (row fields or a model file changed) or
`up_to_date`. A part that is not released now while an earlier run delivered its row is named with why it is held and
how to release it or take it out (`held_in_library`): it can still be placed, and taking it out is the owner's decision.
Row updates merge: plan values win in ecadlib's columns, the plan's `cleared` fields are blanked, and what a person made in
the workbook (sheets, notes, formulas, columns, also one whose name differs from ecadlib's only in case) stays: xlsx_edit
changes the file in place. A dated copy is kept before anything ecadlib did not write is written over. Rows and model
files no longer in the plan are reported (`not_in_plan`) and only deleted with --prune, and only if this tool wrote them.
Unchanged files are not rewritten. Model files written are read back with altium_lib's readers and must contain the
Library Ref / Footprint Ref the row names.

An existing .DbLib/.SVNDbLib is updated, not replaced: settings made in Altium's DbLib editor are kept, missing
tables and field maps are appended, and ConnectionString / SVNRepositoryURL are only rewritten when --win-dir /
--svn-url are given (or the URL is read from `svn info`). Altium opens the workbook through LibraryDatabasePath +
DatabasePathRelative=1 (the .xlsx next to the DbLib), so the library folder can be moved or copied to another PC. The
connection string's Data Source is only what Altium's DbLib editor shows (and uses if the relative option is switched
off): the --win-dir folder, else the fixed C:\\ecadlib\\library placeholder, never this machine's absolute path.

SVN (--svn): <to> is meant to be an SVN working copy; the .SVNDbLib gets SVNRepositoryURL and a LibrarySearchPath
of <url>/SchLib;<url>/PcbLib. With --commit, and `svn` on PATH and <to> a working copy, it runs svn add / delete /
commit for exactly the files it touched; otherwise it prints those commands."""
import argparse, io, json, os, re, shutil, subprocess, sys
from pathlib import Path, PureWindowsPath

from . import altium_lib as AL
from . import altium_native as AN
from . import release_check as RC
from . import sheetsafe as SS
from . import xlsx_edit as XE
from . import fsutil as FS                             # atomic writes, retried while Windows holds a file open
from .fsutil import read_ini_text                     # (text, encoding) of an INI Altium saved
from .altium_export import (COLUMNS, dblib_links, excel_connection, fieldmap_section, table_section)

STATE = "ecadlib_sync.json"
EXT = {"dblib": ".DbLib", "svndblib": ".SVNDbLib"}
KINDS = (("symbol", "SchLib", "Library"), ("footprint", "PcbLib", "Footprint"))


# ------------------------------------------------------------------ plan -> rows
def load_plan(path):
    """plan.json's items as written: model paths stay relative to the plan's folder (sync resolves them against
    `base`), so the change-control bookkeeping that may rewrite plan.json never puts this machine's paths in it.
    A file that is not a plan ({}, a broken entry) raises ValueError before anything is touched (kicad_export.check_plan)."""
    from .kicad_export import PlanError, check_plan
    try:
        items = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise PlanError(f"{path}: not a librarian plan ({e})") from e
    check_plan(items, path)
    return items


def _read_state(statef):
    """ecadlib_sync.json: which rows and files in the DbLib folder are ecadlib's. Whole JSON of another shape (null,
    a list, rows that is not a list) is fsutil.StateError in plain words: read as "nothing is ecadlib's" or half
    read, a sync would treat ecadlib's own rows as someone else's."""
    from .fsutil import StateError, read_state
    what = "ecadlib's record of the rows and files it wrote here"
    state = read_state(statef, what, keys={"rows": list, "files": list, "writers": dict, "unfinished": dict, "renamed": dict,
                                            "columns": dict})
    w = state.get("writers") or {}
    if not all(isinstance(x, str) for k in ("rows", "files") for x in state.get(k) or []) or \
            not all(isinstance(w.get(k) or {}, dict) for k in ("plans", "rows", "files")) or \
            not all(isinstance(c, list) and all(isinstance(x, str) for x in c) for c in (state.get("columns") or {}).values()):
        raise StateError(f"{statef}: not {what} (a row, file or writer entry is of the wrong type)")
    return state


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")     # what no .xlsx file can hold
CELL_MAX = 32767                                          # Excel's cell limit: openpyxl cuts longer text on save
LINK_COLUMNS = ("Part Number", "Library Ref", "Library Path", "Footprint Ref", "Footprint Path")   # always ecadlib's
_LINKS = {c.casefold(): c for c in LINK_COLUMNS}


def cell_text(v):
    """A value as the workbook can hold it: control characters (a \\x0b copied from a datasheet) become spaces, every line break
    a \\n (what XML makes of it), and it is cut to Excel's 32767 characters, so the .xlsx, the .csv and the next run's compare
    all see the same text."""
    return _CTRL.sub(" ", re.sub("\r\n?", "\n", str(v)))[:CELL_MAX]


def column_name(name):
    """A parameter name as a column and DbLib field map: no '|' or line breaks (they split the INI's Options record),
    no control characters. '' when nothing is left."""
    return _CTRL.sub(" ", AL.clean(name)).strip()


def add_columns(cols, names):
    """The names `cols` lacks, added: one column per name whatever its case (the first spelling's), as Excel's ACE
    provider and the DbLib's field maps ignore case: RoHS beside ROHS is one field twice."""
    have = {c.casefold() for c in cols}
    for n in names:
        if n.casefold() not in have:
            have.add(n.casefold())
            cols.append(n)
    return cols


def spelled(row, cols):
    """The row under the spelling `cols` gives its columns; of two names that differ only in case, the first that says
    something."""
    by, out = {}, XE.Row()
    for c in [*cols, *row]:
        by.setdefault(c.casefold(), c)
    for c, v in row.items():
        k = by[c.casefold()]
        if k not in out or (v and not out[k]):
            out[k] = v
    out.at = getattr(row, "at", None)
    return out


_SHEET_BAD = re.compile(r"[\[\]:*?/\\.|\x00-\x1f\x7f]")   # Excel refuses these in a sheet name; ACE turns '.' into '#'; '|' and
                                                        # a line break cut the DbLib's own records (Options, TableName)


def sheet_name(name):
    """A sheet name Excel accepts that Excel's ACE provider exposes unchanged (plus '$'), so the DbLib TableName
    matches it. ACE drops an apostrophe ("Driver's ICs" -> "Drivers ICs$") and turns a '.' into '#'
    ("Res. Networks" -> "Res# Networks$"): the apostrophe is dropped here as well, and '.' becomes '_'."""
    t = _SHEET_BAD.sub("_", str(name).strip()).replace("'", "")
    t = (t or "Misc")[:31]
    return t + "_" if t.lower() == "history" else t      # Excel reserves the sheet name History


_FOLD = str.maketrans({"ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "ł": "l",
                       "Ł": "L", "đ": "d", "Đ": "D", "þ": "th", "Þ": "Th"})      # letters NFKD doesn't split


def data_file_name(name):
    """Base name of the .xlsx / .csv: the package name folded to ASCII ('Bibliothèque' -> 'Bibliotheque'). Altium
    installs 'Bibliothèque.DbLib' fine, but opening a workbook with a non-ASCII file name through the Excel (ACE)
    connection fails for every table (#82, AD26)."""
    import unicodedata
    s = str(name).translate(_FOLD)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r'[^\x20-\x7e]|[<>:"/\\|?*]', "_", s).strip(" .")
    return s if s.strip("_") else "ecadlib"


def dblib_table_paths(lib):
    """The parts workbook a .DbLib / .SVNDbLib reads: LibraryDatabasePath (next to it), else this module's name for it
    (data_file_name: 'Bibliothèque.DbLib' -> 'Bibliotheque.xlsx'). -> (xlsx path, csv mirror path)."""
    lib = Path(lib)
    try:
        db = next((x for x in _sections(read_ini_text(lib)[0]) if x[0] == "DatabaseLinks"), None)
    except (OSError, ValueError):
        db = None
    path = (_kv(db[1]) if db else {}).get("LibraryDatabasePath", "").strip()
    names = ([PureWindowsPath(path).stem] if path else []) + [data_file_name(lib.stem), lib.stem]
    for n in names:
        if (lib.parent / f"{n}.xlsx").is_file() or (lib.parent / f"{n}.csv").is_file():
            return lib.parent / f"{n}.xlsx", lib.parent / f"{n}.csv"
    return lib.parent / f"{names[0]}.xlsx", lib.parent / f"{names[0]}.csv"


def table_of(item):
    """Sheet name from the workspace folder (Components/Capacitors -> Capacitors); see sheet_name."""
    return sheet_name((item.get("folder") or "Misc").rstrip("/").rsplit("/", 1)[-1])


def sheet_names(items, tables=()):
    """{id(item): sheet} for the items whose folder would share a sheet with another folder only because sheet names
    are cut to Excel's 31 characters: the first folder (in name order) keeps the sheet, the others end in ~2, ~3
    ('Optoelectronics and Light Em~2'). Folders differing only in case share a sheet on purpose (Excel ignores
    case). tables: the workbook's sheets (a new name never takes one of them)."""
    raw = lambda it: (it.get("folder") or "Misc").rstrip("/").rsplit("/", 1)[-1].strip() or "Misc"
    full = lambda it: _SHEET_BAD.sub("_", raw(it)).replace("'", "").lower()
    groups, first = {}, {}
    for it in items:
        groups.setdefault(table_key(sheet_name(raw(it))), set()).add(full(it))
        first.setdefault(full(it), raw(it))
    taken = {table_key(t) for t in tables} | set(groups)
    alias = {}
    for names in groups.values():
        n = 2
        for f in sorted(names)[1:]:
            while table_key(cand := f"{sheet_name(first[f])[:28]}~{n}") in taken:
                n += 1
            taken.add(table_key(cand))
            alias[f] = cand
            n += 1
    return {id(it): alias[full(it)] for it in items if full(it) in alias}


def table_key(name):
    """One table under every spelling it has had: a sheet name, a DbLib TableName ('$' at the end), the name ACE
    gave it ('#' for '.', no apostrophe) or an older ecadlib wrote ('.', apostrophe), in any case."""
    name = str(name)
    return sheet_name(name[:-1] if name.endswith("$") else name).replace("#", "_").lower()


def _steps(to, rel):
    """The STEP files (paths relative to the library folder) the recipe of library <to>/<rel> names: the
    ecadlib_3d/<stem>_<k>/ files altium_native writes beside a PcbLib."""
    from .ledger import step_files
    return {f"{rel.split('/')[0]}/{s}" for s in step_files(Path(to) / rel)}


def plan_row(item, rules=None):
    """The DbLib row for one plan item, columns in altium_export order, then any extra plan parameters; parameter
    columns in the rules' house names ([parameters] names)."""
    row = {c: "" for c in COLUMNS}
    row.update({"Description": cell_text(item.get("description", "")), "Comment": cell_text(item.get("comment", ""))})
    for p in item.get("parameters", []):            # a parameter named like a key / link column never replaces it
        n = column_name(p["name"])
        if n and n.casefold() not in _LINKS:
            row[n] = cell_text(p["value"])
    row["Part Number"] = cell_text(item["name"])
    for k, d, w in KINDS:
        ref = (item.get(k) or {}).get("ref") or ""
        row[f"{w} Ref"] = AL.lib_name(ref) if ref else ""      # the name inside the file ('Ω' is stored as 'Ohm')
        row[f"{w} Path"] = f"{d}\\{AL.file_stem(ref)}.{d}" if ref else ""
    from .rules import house_row
    return house_row(row, rules)


# ------------------------------------------------------------------ parts table (xlsx + csv)
class Kept(str):
    """A cell from the workbook that is not text (a number, date, true/false or formula someone put in a column of
    their own): it compares as its text, and is written back as it was (raw)."""
    def __new__(cls, text, raw):
        o = str.__new__(cls, text)
        o.raw = raw
        return o


def _cell_in(c, keep):
    v = c.value
    if v is None:
        return ""
    if not keep or (isinstance(v, str) and c.data_type != "f"):
        return str(v)
    return Kept(XE.shown(v), v)


def read_tables(xlsx, keep=False):
    """{sheet: (header, [row dicts])} from an existing parts workbook; {} if there is none. Values are text; keep=True
    (dblib-sync) reads formulas as formulas and returns non-text cells as Kept, so they are written back unchanged."""
    if not Path(xlsx).exists():
        return {}
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=not keep)
    out = {}
    try:
        for ws in wb.worksheets:
            rows = [[_cell_in(c, keep) for c in r] for r in ws.iter_rows()]
            if not rows:
                continue
            cols = [(i, h) for i, h in enumerate(rows[0]) if h and h not in rows[0][:i]]   # by position: a blank header
            hdr = [h for _, h in cols]              # column must not shift the hand columns right of it; a name twice: the first
            out[ws.title] = (hdr, [{h: r[i] if i < len(r) else "" for i, h in cols} for r in rows[1:] if any(r)])
    finally:
        wb.close()
    return out


def parts_sheet(cols):
    """A sheet with these columns is a component table: it has the Part Number and a link to a model."""
    return "Part Number" in cols and bool(set(LINK_COLUMNS[1:]) & set(cols))


def open_tables(xlsx, own=lambda sheet, heading: heading in COLUMNS):
    """The parts workbook (its path, or its bytes), open to be changed in place (xlsx_edit.Book) -> (workbook, {sheet: (columns,
    [XE.Row])}): what read_tables(keep=True) reads, every row with its place; a name two columns share (in any case) is the
    column's that ecadlib made (own), else the first one's, and a link column has ecadlib's spelling. (None, {}) when there is no
    file; a file that is no workbook any more is a StateError (a crashed Excel, a sync client's half copy)."""
    if not isinstance(xlsx, bytes) and not Path(xlsx).exists():
        return None, {}
    out = {}
    try:
        book = XE.Book(xlsx)
        book.own = own
        for t, g in book.values.items():
            heads, book.twins[t] = XE.header(g.get(1, {}), lambda h: own(t, h))
            book.heads[t] = {k: c for k, (c, _) in heads.items()}
            cols = {c: _LINKS.get(k, h) for k, (c, h) in sorted(heads.items(), key=lambda x: x[1][0])}
            rows = []
            for r in sorted(g):
                if r > 1:
                    row = XE.Row({h: _cell_in(g[r][c], True) if c in g[r] else "" for c, h in cols.items()})
                    row.at = (t, r)
                    rows.append(row)
            if g:
                out[t] = (list(cols.values()), rows)
    except OSError:
        raise
    except Exception as e:
        if not isinstance(xlsx, bytes) and Path(xlsx).read_bytes()[:4] == b"\xd0\xcf\x11\xe0":    # whole, but no .xlsx inside
            err = FS.StateError(f"{xlsx}: the parts workbook cannot be read: it opens only with a password, or it is an old .xls")
            err.hint = ("open it in Excel and save it as .xlsx without a password (File > Info > Protect Workbook > Encrypt "
                        "with Password, empty the box), then sync again")
            raise err from e
        err = FS.StateError(f"{xlsx}: the parts workbook cannot be read, it is damaged or no .xlsx file ({e})")
        err.hint = ("restore it from a backup or version control; or move it out of the folder and sync again, which writes "
                    "ecadlib's rows anew (sheets and columns added by hand are only in the old file)")
        raise err from e
    return book, out


def change_tables(book, old, tables, name):
    """The workbook `book` (of open_tables, which read `old` from it) with the rows of `tables` in it and everything else as it was
    -> (the new file's bytes, `tables` as they stand in it, and what XE.update tells: the cells of a person's that go with their
    row, the lines that are empty now). The new file is read back before anyone gets it: a workbook ecadlib cannot change for
    certain is a StateError."""
    from collections import Counter
    from xml.etree import ElementTree
    free = [t for t, g in book.values.items() if not g]
    other = [t for t in book.values if t not in old and t not in free]
    sheets = {t: [o for o in old if table_key(o) == table_key(t)] or [o for o in free if table_key(o) == table_key(t)][:1] for t in tables}

    def text(v):                                        # (a formula follows a sheet to its new name; openpyxl drops x005F_)
        return "=" if isinstance(v, Kept) and v[:1] == "=" else str(v).replace("x005F_", "")

    def rows(got):
        return {t: ({c.casefold() for c in cols}, Counter(frozenset((c.casefold(), text(v)) for c, v in r.items() if v) for r in rs))
                for t, (cols, rs) in got.items() if t in tables}

    def theirs(b, ts):
        """A person's cells: those in no column Altium reads, and the other sheets."""
        cells = {t: {(r, c): text(_cell_in(v, True)) for r, row in g.items() for c, v in row.items()} for t, g in b.values.items()}
        return (Counter(v for t in ts for (r, c), v in cells[t].items() if r > 1 and c not in b.heads[t].values()),
                {t: cells[t] for t in other})
    try:
        lost, emptied = XE.update(book, tables, sheets, {t: {r.at[1] for r in rs} for t, (_, rs) in old.items()}, cell_text)
        data = book.save()
        for x in book.parts.values():
            if isinstance(x, str):                      # (a part that was changed)
                ElementTree.fromstring(x.encode())
        new, got = open_tables(data, book.own)
        beside, others = theirs(book, old)
        beside -= Counter(text(_cell_in(v, True)) for _, v in lost)
        why = "" if rows(got) == rows(tables) and theirs(new, tables) == (beside, others) else "what it reads back is not what it wrote"
    except FS.StateError:
        raise
    except Exception as e:
        why = f"{type(e).__name__}: {e}"
    if why:
        err = FS.StateError(f"{name}: ecadlib cannot change this workbook without harm to what is in it, so it is left as it was ({why})")
        err.hint = "open it in Excel or LibreOffice, save it there once as .xlsx, close it and sync again"
        raise err
    return data, {t: got[t] for t in tables}, lost, emptied


def write_xlsx(path, tables):
    """A new parts workbook."""
    import openpyxl
    from openpyxl.cell.cell import TYPE_STRING
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, (hdr, rows) in tables.items():
        ws = wb.create_sheet(name)
        # all text: "=Value" is a parameter, not a formula; '0402' stays '0402'; the header too (a column named
        # "=HYPERLINK(..)" is text). Only a Kept cell (a number, date or formula read from the workbook) keeps its type.
        for vals in [hdr] + [[r.get(c, "") for c in hdr] for r in rows]:
            ws.append([v.raw if isinstance(v, Kept) else cell_text(v) for v in vals])
            for c, v in zip(ws[ws.max_row], vals):
                if isinstance(c.value, str) and not isinstance(v, Kept):
                    c.data_type = TYPE_STRING
        ws.freeze_panes = "B2"
    tmp = Path(path).with_name(f"{Path(path).name}.{os.getpid()}.tmp")   # its own name: two runs never share one
    try:
        wb.save(tmp)
        FS.replace(tmp, path)               # retried on Windows while Altium's DbLib connection or Excel holds it
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def csv_text(tables):
    cols = ["Table"]
    for hdr, _ in tables.values():
        add_columns(cols, hdr)
    buf = io.StringIO()
    w = SS.DictWriter(buf, cols, lineterminator="\n", param_refs=True)    # =Value stays; =HYPERLINK(...) does not
    w.writeheader()
    for name, (_, rows) in tables.items():
        for r in rows:
            w.writerow({"Table": name, **spelled(r, cols)})
    return buf.getvalue()


# ------------------------------------------------------------------ .DbLib / .SVNDbLib INI
def _sections(text):
    secs = []
    for ln in text.replace("\r\n", "\n").split("\n"):
        if re.fullmatch(r"\[[^\]=]+\]", ln.strip()):
            secs.append([ln.strip()[1:-1], []])
        elif secs and ln.strip():
            if "=" in ln or not secs[-1][1]:
                secs[-1][1].append(ln)
            else:                                       # the rest of a name with a line break in it (see _CUT)
                secs[-1][1][-1] += "\n" + ln
    return secs


PLACEHOLDER_DIR = r"C:\ecadlib\library"      # the Data Source folder unless --win-dir names one


def win_folder(win_dir=None):
    """The Windows folder the connection string names: --win-dir, else PLACEHOLDER_DIR on every OS. Never the library's
    own absolute path: Altium reads the workbook through LibraryDatabasePath + DatabasePathRelative=1 (next to the
    DbLib), and a machine path would stop the folder from being portable."""
    return PureWindowsPath(win_dir or PLACEHOLDER_DIR)


def _kv(lines):
    return dict(ln.split("=", 1) for ln in lines if "=" in ln)


_CUT = re.compile(r"[|\r\n]")                           # what cuts a record of the .DbLib: older versions wrote names with it
_OPTION = re.compile(r"(?:^|\|)(FieldName|TableNameOnly|FieldNameOnly|FieldType|ParameterName|VisibleOnAdd|AddMode|RemoveMode|UpdateMode)=")


def _options(lines):
    """The Options record of a [FieldMapN], whole also when a name in it holds what cuts it."""
    parts = _OPTION.split("\n".join(lines).removeprefix("Options="))
    return dict(zip(parts[1::2], parts[2::2]))


def _same_tables(secs, names, num):
    """-> (secs, names) with each wanted table ({'Drivers ICs$': cols}) held by one [TableN] section. A section naming
    it in another spelling (table_key: "Driver's ICs$" an older ecadlib wrote, "Res# Networks$" Altium saved from
    ACE) is renamed to it, or dropped when another section already has it; its [FieldMapN] sections follow it
    (renamed, or dropped when the kept table maps that column already). A section differing only in case is kept as
    it is, and names takes its spelling."""
    want = {table_key(tn): tn for tn in names}
    groups = {}
    for s in secs:
        if num(s, "Table") is not None:
            tn = _kv(s[1]).get("TableName", "")
            if tn and table_key(tn) in want:
                groups.setdefault(table_key(tn), []).append(s)
    rename, drop, keep_name = {}, [], {}
    for k, ss in groups.items():
        tn = want[k]
        keep = next((s for s in ss if _kv(s[1])["TableName"].lower() == tn.lower()), ss[0])
        keep_name[k] = _kv(keep[1])["TableName"] if _kv(keep[1])["TableName"].lower() == tn.lower() else tn
        for s in ss:
            old = _kv(s[1])["TableName"]
            if old != keep_name[k]:
                rename[old] = keep_name[k]
            if s is not keep:
                drop.append(s)
    names = {keep_name.get(table_key(tn), tn): cols for tn, cols in names.items()}
    if not rename:
        return secs, names
    dropped = {id(s) for s in drop}
    secs = [s for s in secs if id(s) not in dropped]
    for s in secs:
        if num(s, "Table") is not None and _kv(s[1]).get("TableName") in rename:
            s[1] = [f"TableName={rename[_kv(s[1])['TableName']]}" if ln.split("=", 1)[0] == "TableName" else ln for ln in s[1]]
        elif s[0] == "DatabaseLinks" and _kv(s[1]).get("LastFocusedTable") in rename:
            s[1] = [f"LastFocusedTable={rename[_kv(s[1])['LastFocusedTable']]}" if ln.split("=", 1)[0] == "LastFocusedTable"
                    else ln for ln in s[1]]
    fm = [s for s in secs if num(s, "FieldMap") is not None]
    have = {_options(s[1]).get("FieldName", "").lower() for s in fm if _options(s[1]).get("TableNameOnly") not in rename}
    gone = set()
    for s in fm:
        o = _options(s[1])
        t = o.get("TableNameOnly")
        if t not in rename:
            continue
        o["TableNameOnly"], o["FieldName"] = rename[t], f"{rename[t]}.{o.get('FieldNameOnly', '')}"
        if o["FieldName"].lower() in have:
            gone.add(id(s))
            continue
        have.add(o["FieldName"].lower())
        s[1] = ["Options=" + "|".join(f"{a}={b}" for a, b in o.items())]
    return [s for s in secs if id(s) not in gone], names


def dblib_update(existing, tables, links, override=()):
    """New or merged INI text. tables: {sheet: columns} (sheet names without '$'); links: kwargs for
    altium_export.dblib_links; override: [DatabaseLinks] keys whose template value replaces the existing one."""
    names = {t + "$": [c for c in cols if not _CUT.search(c)] for t, cols in tables.items()}
    tmpl = dblib_links(last_table=next(iter(names), ""), **links)
    if not existing:
        L = list(tmpl)
        for i, tn in enumerate(names, 1):
            L += table_section(i, tn)
        fm = 0
        for tn, cols in names.items():
            for c in cols:
                fm += 1
                L += fieldmap_section(fm, tn, c)
        return "\r\n".join(L) + "\r\n"
    secs = _sections(existing)
    link_tmpl = _kv(tmpl[3:])
    db = next((s for s in secs if s[0] == "DatabaseLinks"), None)
    if db is None:
        db = ["DatabaseLinks", []]
        secs.insert(1 if secs and secs[0][0] == "OutputDatabaseLinkFile" else 0, db)
    have = _kv(db[1])
    for k, v in link_tmpl.items():
        if k not in have:
            db[1].append(f"{k}={v}")
        elif k in override and have[k] != v:
            db[1] = [f"{k}={v}" if ln.split("=", 1)[0] == k else ln for ln in db[1]]
    num = lambda s, p: int(s[0][len(p):]) if s[0].startswith(p) and s[0][len(p):].isdigit() else None
    before = len(secs)
    secs, names = _same_tables(secs, names, num)
    tabs = {_kv(s[1]).get("TableName") for s in secs if num(s, "Table") is not None}
    fmaps, cut = {}, set()                    # a map its heading cuts, and a second one of a column in another case, go (older
    for s in secs:                            # versions wrote them)
        if num(s, "FieldMap") is not None and (f := _options(s[1]).get("FieldName")):
            if fmaps.setdefault(f.lower(), f) != f or _CUT.search(f):
                cut.add(id(s))
    secs = [s for s in secs if id(s) not in cut]
    if len(secs) < before:                    # [Table1].. and [FieldMap1].. stay numbered without gaps
        for p in ("Table", "FieldMap"):
            for i, s in enumerate((s for s in secs if num(s, p) is not None), 1):
                s[0] = f"{p}{i}"
    ti = max([num(s, "Table") or 0 for s in secs] + [0])
    fi = max([num(s, "FieldMap") or 0 for s in secs] + [0])
    last_t = max([k for k, s in enumerate(secs) if num(s, "Table") is not None] + [secs.index(db)])
    new_t, new_f = [], []
    for tn, cols in names.items():
        if tn not in tabs:
            ti += 1
            sec = table_section(ti, tn)
            new_t.append([sec[0][1:-1], sec[1:]])
        for c in cols:
            if f"{tn}.{c}".lower() not in fmaps:
                fi += 1
                sec = fieldmap_section(fi, tn, c)
                new_f.append([sec[0][1:-1], sec[1:]])
    secs = secs[:last_t + 1] + new_t + secs[last_t + 1:] + new_f
    return "".join(f"[{n}]\r\n" + "".join(ln.replace("\n", "\r\n") + "\r\n" for ln in body) for n, body in secs)


def check_existing_dblib(lib, fname, name):
    """An existing .DbLib / .SVNDbLib at the target must be ecadlib's kind (an Excel workbook next to it): merging
    into a company's Access / SQL Server database library would switch it to ecadlib's workbook and break it."""
    if not Path(lib).is_file():
        return
    db = next((s for s in _sections(read_ini_text(lib)[0]) if s[0] == "DatabaseLinks"), None)
    kv = _kv(db[1]) if db else {}
    typ, path = kv.get("LibraryDatabaseType", "").strip(), kv.get("LibraryDatabasePath", "").strip()
    ours = {f"{fname}.xlsx".lower(), f"{name}.xlsx".lower()}
    if typ and typ.lower() != "microsoft excel":
        raise ValueError(f"{lib} is a {typ} database library, not ecadlib's Excel one: it is left as it is. "
                         "Sync into another folder, or pass another --name")
    if path and PureWindowsPath(path).name.lower() not in ours:
        raise ValueError(f"{lib} reads the workbook {path}, not ecadlib's {fname}.xlsx: it is left as it is. "
                         "Sync into another folder, or pass another --name")


# ------------------------------------------------------------------ svn
def run_cmd(cmd, cwd=None):
    from .progpath import resolved                   # svn from PATH, never a copy in the current folder (review 2026-11-23, 2.6)
    try:
        cmd = resolved(cmd, avoid=[cwd])
    except FileNotFoundError as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def svn_info(target, runner=run_cmd, which=shutil.which):
    """Working-copy URL of target, or None (no svn on PATH, or not a working copy)."""
    if not which("svn"):
        return None
    r = runner(["svn", "info", "--show-item", "url", str(target)])
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def svn_commands(written, removed, message):
    """svn add/delete/commit for exactly the paths (relative to the working copy root) this run touched."""
    written, removed = sorted(set(written)), sorted(set(removed))
    # every folder above a path (add --parents schedules new ones, and svn refuses to commit a child of an added
    # folder that is not committed with it); an unchanged versioned folder at --depth empty commits nothing
    dirs = sorted({"/".join(p.split("/")[:i]) for p in written + removed for i in range(1, p.count("/") + 1)})
    cmds = []
    if written:
        cmds.append(["svn", "add", "--force", "--parents", *written])
    if removed:
        cmds.append(["svn", "delete", "--force", *removed])
    if written or removed:
        cmds.append(["svn", "commit", "--depth", "empty", "-m", message, *dirs, *written, *removed])
    return cmds


def svn_step(target, written, removed, commit=False, message="ecadlib dblib-sync", runner=run_cmd, which=shutil.which):
    """Run (commit=True, svn available, target is a working copy) or just return the svn commands."""
    cmds = svn_commands(written, removed, message)
    res = {"commands": [" ".join(_q(c) for c in cmd) for cmd in cmds], "ran": False, "output": []}
    if not cmds:
        res["note"] = "nothing to commit"
    elif not commit:
        res["note"] = "run these in the working copy (or pass --commit)"
    elif not which("svn"):
        res["note"] = "svn is not on PATH: run these by hand"
    elif runner(["svn", "info", str(target)]).returncode != 0:
        res["note"] = f"{target} is not an svn working copy: check it out first, then run these"
    else:
        known = _svn_known(target, removed, runner)
        if known is not None and set(known) != set(removed):    # svn delete of one fails, and the whole commit with it
            res["not_versioned"] = sorted(set(removed) - set(known))
            cmds = svn_commands(written, known, message)
            res["commands"] = [" ".join(_q(c) for c in cmd) for cmd in cmds]
        for cmd in cmds:
            r = runner(cmd, cwd=str(target))
            res["output"].append((r.stdout or "") + (r.stderr or ""))
            if r.returncode != 0:
                res["error"] = f"{cmd[1]} failed (exit {r.returncode})"
                break
        else:
            res["ran"] = True
    return res


def _svn_known(target, paths, runner):
    """The paths svn has (versioned or scheduled, here mostly missing: the sync deleted them), or None when svn's
    answer can't be read. A file svn never added (an older ecadlib's recipe, commands never run) has no entry."""
    if not paths:
        return []
    r = runner(["svn", "status", "--xml", "-v", "--depth", "empty", *sorted(set(paths))], cwd=str(target))
    try:
        from xml.etree import ElementTree as ET
        root = ET.fromstring(r.stdout or "")
    except Exception:
        return None
    known = set()
    for e in root.iter("entry"):
        st = e.find("wc-status")
        if st is not None and st.get("item") not in ("unversioned", "ignored", "none"):
            known.add(e.get("path", "").replace("\\", "/"))       # Windows svn prints PcbLib\X.PcbLib
    return [p for p in paths if p in known]


def _q(s):
    return f'"{s}"' if re.search(r"[\s()&|;<>]", s) else s


# ------------------------------------------------------------------ sync
def _readback(path, kind, ref):
    """None if the written model reads back with altium_lib and holds `ref`, else the problem."""
    fname = re.sub(r"(\.\d+)?\.tmp$", "", Path(path).name)       # the file it becomes, not the temporary copy
    try:
        names = ([c["name"] for c in AL.read_schlib(path)[1]] if kind == "SchLib"
                 else [f["name"] for f in AL.read_pcblib(path)])
    except Exception as e:
        return f"{fname} does not read back: {type(e).__name__}: {str(e).replace(Path(path).name, fname)}"
    want = AL.lib_name(ref)                       # as the file stores it ('Ω' -> 'Ohm')
    return None if want in names else f"{fname} holds {names}, not {want!r}"


def readback_problems(item, base="."):
    """_readback of a plan item's .SchLib / .PcbLib files (paths absolute or relative to base) -> [problem]: a file
    named for one part that holds another's model. altium365 push and change control's first release (change_gate
    Guard.baseline) refuse such a part as dblib-sync does; a missing file or another format is left to them."""
    out = []
    for k, d, _ in KINDS:
        f, ref = (item.get(k) or {}).get("file"), (item.get(k) or {}).get("ref")
        p = Path(base) / f if f and not Path(f).is_absolute() else Path(f or "")
        if f and ref and p.suffix.lower() == f".{d.lower()}" and p.is_file():
            err = _readback(p, d, ref)
            if err:
                out.append(err)
    return out


def _copy_recipe(to, src, dst):
    """AN.copy_recipe, -> the files it wrote (recipe, STEP files, .ecadstate) relative to `to`, for svn."""
    st = dst.with_name(dst.name + AN.STATE_EXT)
    before = st.read_bytes() if st.is_file() else None
    paths = [Path(p) for p in AN.copy_recipe(src, dst)]
    if st.is_file() and st.read_bytes() != before:
        paths.append(st)
    return [p.relative_to(to).as_posix() for p in paths]


def _released_source(lg, it, src, kind, stage, base, staged):
    """The library file (with its recipe and the STEP files it names) to copy for a released part, as its ledger head
    has them. publish_guard settled the library, but an editor saving afterwards takes no lock: what was saved since
    must not be shipped as the released revision. The bytes checked here are staged (in `stage`) and copied from
    there, so nothing saved later reaches the copy either. -> (path to copy from, note or None)"""
    head = lg.head(it["name"]) if it.get("status") != "held" else None
    rec = next((r for r in ((head or {}).get("files") or {}).values()
                if (Path(r["path"]) if Path(r["path"]).is_absolute() else base / r["path"]).resolve() == src.resolve()),
               None)
    if rec is None:
        return src, None
    key = f"{src.resolve()}\0{rec['sha256']}\0{it['name']}"
    if key in staged:
        return staged[key]
    import hashlib
    from . import ledger as LG
    d = Path(stage) / hashlib.sha256(key.encode()).hexdigest()[:16]
    d.mkdir(parents=True, exist_ok=True)
    f = d / src.name
    from . import change_gate as CG
    data, was = CG.released_bytes(lg, it, src, base)
    f.write_bytes(data)
    moved = [src.name] if was else []

    def released(on, sha):
        """on's bytes when they are the released ones (sha), else the blob store's copy (noted)."""
        b = on.read_bytes() if on.is_file() else None
        if sha is None or (b is not None and LG.sha_bytes(b) == sha):
            return b
        moved.append(on.name)
        return lg.get_bytes(sha)
    side, rp = src.with_name(src.name + AN.EXT), f.with_name(f.name + AN.EXT)
    rb = released(side, rec.get("ecadbuild"))
    if rb is not None:
        rp.write_bytes(rb)
    steps = rec.get("steps") or {}
    for s in LG.step_files(f):                # the STEP files the (released) recipe names
        sb = released(src.parent / s, steps.get(s))
        if sb is not None:
            (d / s).parent.mkdir(parents=True, exist_ok=True)
            (d / s).write_bytes(sb)
    note = (f"{', '.join(moved)} changed while this ran (an edit saved meanwhile): the released revision "
            f"r{head.get('revision')} was copied, the edit is settled by the next ecadlib run") if moved else None
    staged[key] = (f, note)
    return f, note


SYNC_WAIT = 600                               # seconds a sync waits for another one into the same DbLib folder


def sync(plan, target_dir, mode="dblib", name="ecadlib", prune=False, win_dir=None, svn_url=None,
         dry_run=False, base=None, runner=run_cmd, which=shutil.which, rules=None, overwrite_edits=False,
         forget_missing=False, take_over_rows=False):
    """Bring <target_dir> in line with the plan. plan: a plan.json path, or its items (model paths absolute or
    relative to `base`). Returns {"results": [...], "written": [...], "removed": [...], "dblib": path, ...};
    results are {"name", "action", "detail", "table"} with action added/updated/up_to_date/held/skipped/error,
    and not_in_plan/removed for rows (kind "row") and model files (kind "file") the plan no longer has; a pruned
    footprint's STEP files (ecadlib_3d/..., written by ecadlib) are results with kind "3d".
    A model file changed in Altium since ecadlib's copy was built there is left as it is (a note says so) unless
    overwrite_edits (ecadlib.altium_native, <file>.ecadstate). forget_missing: drop the claim of a plan folder that
    released rows here and is gone (its rows are kept, as the library's own). A row already in the table that ecadlib
    did not write (typed in by hand) is left as it is and its part is an error, unless take_over_rows. A real sync holds the library lock throughout
    (change control: the model files copied are the settled ones)."""
    if mode not in EXT:
        raise ValueError(f"mode must be one of {sorted(EXT)}")
    lib_dir = Path(base or (Path(plan).parent if isinstance(plan, (str, Path)) else "."))
    if isinstance(plan, (str, Path)):          # before any lock: a mistyped path leaves nothing behind
        from .fsutil import require_file
        require_file(plan)
    if dry_run:
        return _sync(plan, target_dir, mode, name, prune, win_dir, svn_url, dry_run, base, runner, which, rules,
                     overwrite_edits, forget_missing=forget_missing, take_over_rows=take_over_rows)
    import contextlib, tempfile
    from . import change_gate as CG
    from .fsutil import plan_lock
    with CG.publishing(lib_dir), contextlib.ExitStack() as held, \
            tempfile.TemporaryDirectory(prefix="ecadlib-dblib-") as stage:
        def hold():
            if not held.enter_context(plan_lock(Path(target_dir) / ".ecadlib", name="sync.lock", timeout=SYNC_WAIT)):
                raise ValueError(f"{target_dir}: another sync into this DbLib folder is running (waited {SYNC_WAIT:g} s"
                                 " for .ecadlib/sync.lock); wait for it to finish and run again")
        return _sync(plan, target_dir, mode, name, prune, win_dir, svn_url, dry_run, base, runner, which, rules,
                     overwrite_edits, stage=stage, forget_missing=forget_missing, hold=hold,
                     take_over_rows=take_over_rows)


def _sync(plan, target_dir, mode, name, prune, win_dir, svn_url, dry_run, base, runner, which, rules, overwrite_edits,
          stage=None, forget_missing=False, hold=None, take_over_rows=False):
    items = load_plan(plan) if isinstance(plan, (str, Path)) else plan
    base = Path(base or (Path(plan).parent if isinstance(plan, (str, Path)) else "."))
    to = Path(target_dir)
    from .rules import KEY_COLUMNS, param_name, resolve
    rules = resolve(rules, base)                            # house parameter names: ecadlib.toml found from the plan
    if not name or name in (".", "..") or Path(name).name != name or PureWindowsPath(name).name != name:
        raise ValueError(f"--name {name!r} is a file name, not a path: use --to for the folder")
    check_existing_dblib(to / f"{name}{EXT[mode]}", data_file_name(name), name)
    from .kicad_export import unnamed
    left = unnamed(items, plan)                             # held entries without a name: publish_guard leaves them out
    if len(left) == len(items) and isinstance(plan, (str, Path)) and any((to / f).exists() for f in (STATE, f"{name}{EXT[mode]}")):
        raise ValueError(f"{plan} has no parts: syncing it would empty the library {name}{EXT[mode]} in {to}; "
                         "nothing written (delete the library folder by hand if that is what you want)")
    from . import change_gate as CG                        # change control (#105): hand edits settle first; a held
    if not dry_run:                                         # change syncs the released revision
        CG.publish_guard(plan if isinstance(plan, (str, Path)) else base, items, mode, rules=rules, base=base)
    else:
        for it, said in left:
            print(f"  {said}", file=sys.stderr)
            items = [i for i in items if i is not it]
    if hold:                                # several plan folders' syncs into one DbLib folder: one at a time from
        hold()                              # the state read to the write (or one drops the other's rows)
    fname = data_file_name(name)
    xlsx, csvf, lib, statef = to / f"{fname}.xlsx", to / f"{fname}.csv", to / f"{name}{EXT[mode]}", to / STATE
    state = _read_state(statef) if statef.exists() else {}
    managed_rows, managed_files = set(state.get("rows", [])), set(state.get("files", []))
    # an older ecadlib named the workbook after the package ('Bibliothèque.xlsx'), which Altium can't open: move to
    # the ASCII name, keeping the rows (and columns added by hand) of the old one
    legacy = [f for f in (to / f"{name}.xlsx", to / f"{name}.csv") if fname != name and f.exists()]
    old_xlsx = to / f"{name}.xlsx"
    from_legacy = old_xlsx in legacy and not xlsx.exists()
    from . import ledger as LG
    pf = CG.lib_folder(base)
    own_lg = LG.Ledger(pf)
    own_lg = own_lg if own_lg.exists() else None
    # which columns of a sheet ecadlib made, besides COLUMNS (`columns` in the state): any other is a person's. A state written
    # before that was recorded: those of the parameters this plan released
    made = {table_key(t): set(c) for t, c in (state.get("columns") or {}).items()}
    released = {param_name(column_name(p["name"]), rules) for e in own_lg.lines() for p in (e.get("item") or {}).get("parameters") or []} \
        if own_lg is not None and state.get("columns") is None else set()
    own_col = lambda t, c: c in COLUMNS or c in made.get(table_key(t), released)
    book, old = open_tables(old_xlsx if from_legacy else xlsx, own_col)
    # any other sheet (notes, a change log, prices or stock by part number) is the person's: never read as parts, never changed
    others = {t for t, (h, _) in old.items() if not parts_sheet(h)}
    old = {t: v for t, v in old.items() if t not in others}
    # a sheet without a value in it (cleared by hand, formatting or a picture only) takes the parts of its name, in any case
    empty = {table_key(t): sheet_name(t) for t, g in (book.values.items() if book is not None else ()) if not g}
    others |= book.taken if book is not None else set()

    def free(t):                                        # a category named like a sheet of the person's own: a sheet beside it,
        n, c = 2, t                                     # unless its parts have their sheet already (Resistors; theirs is Resistor's)
        while table_key(c) in {table_key(o) for o in others} - {table_key(k) for k in tables}:
            c, n = f"{t[:28]}~{n}", n + 1
        return c
    tables = {}
    for t, (h, rows) in old.items():                    # a sheet an older ecadlib named "Driver's ICs": ACE's name
        t = next((k for k in tables if table_key(k) == table_key(t)), sheet_name(t))
        hdr, rs = tables.setdefault(t, ([], []))
        add_columns(hdr, h)
        rs += [spelled(r, hdr) for r in rows]
    # Altium Part Numbers ignore case (ACE compares text without it): a row is found, and a duplicate told, by the
    # case-folded Part Number, so a part renamed SS34 -> ss34 updates its row instead of adding a second one
    _pk = lambda pn: str(pn or "").casefold()
    managed = lambda pn: _pk(pn) in {_pk(m) for m in managed_rows}
    # the record is written before the table (`unfinished`: the new rows of that run), so a run stopped anywhere is
    # continued by the next one (X4): a row it did write is ecadlib's, one it did not get to (or one a person typed since)
    # is not; and a row someone deleted from the table is nobody's
    there, unfinished = {}, state.get("unfinished") or {}
    for _, rows in tables.values():
        for r in rows:
            there.setdefault(_pk(r.get("Part Number")), r)
    managed_rows = {m for m in managed_rows if _pk(m) in there and all(
        there[_pk(m)].get(c, "") == v for c, v in (unfinished.get(m) or {}).items())}

    def own_row(pn):                                    # the row is ecadlib's, under the plan's spelling only
        managed_rows.difference_update({m for m in managed_rows if _pk(m) == _pk(pn)})
        managed_rows.add(pn)
        for k in [k for k in row_writers if _pk(k) == _pk(pn) and k != pn]:
            row_writers.setdefault(pn, []).extend(row_writers.pop(k))
        row_writers[pn] = sorted(set(row_writers.get(pn, [])) | {me})
    # change control is per plan folder, but one library folder can take the parts of several (one plan folder per
    # BOM): which plan folders wrote each row (`writers` in the state; a row this plan's ledger records as published
    # here, for a state written before), so one plan never changes a model file or a row's identity another plan
    # released, and --prune only removes this plan's rows. A plan is its id (CG.plan_id, R-FX15-2), not its path: a
    # renamed plan folder or a moved library folder is still the same plan; `plans` keeps where each was last seen
    # (relative to the library folder), to read its ledger (a plan whose head is this release agrees) and to tell a
    # plan folder that is gone (stale: forget_missing drops its claim)
    writers = state.get("writers") or {}
    plans = {k: dict(v) for k, v in (writers.get("plans") or {}).items() if isinstance(v, dict)}
    here = lambda p: Path(p) if Path(p).is_absolute() else to / p
    me = CG.plan_id(pf, create=not dry_run)            # (a second live folder with this id: a copy, R-FX18-1)
    seen = CG.seen_places(plans.get(me), to) if me else []
    me = (CG.target_plan_id(pf, seen, create=not dry_run) if me else None) or CG.project_key(to, pf)

    def same_folder(a, b):
        try:
            return os.path.samefile(a, b)
        except OSError:
            return False

    def norm_writer(w):                                 # a plan folder's path (an ecadlib before plan ids): its id
        w = str(w)
        if CG.is_plan_id(w) or w == "?":
            return w
        if same_folder(here(w), pf):
            return me
        other = CG.plan_id(here(w), create=False) if CG.plan_at(here(w)) else None
        plans.setdefault(other or w, {"path": w})
        return other or w
    # a plan folder made again where it was (deleted and run again, its .ecadlib/ lost), or copied with the library
    # it syncs into (the copy gets an id of its own), is the plan recorded there, as before plan ids: a writer last
    # seen at this folder's own place, which no longer holds that id
    again = {w for w, v in plans.items() if CG.is_plan_id(w) and CG.was_here(v, to, pf, w)}
    norm = lambda w: me if w in again else norm_writer(w)
    row_writers = {k: sorted({norm(x) for x in (v if isinstance(v, list) else [v])})
                   for k, v in (writers.get("rows") or {}).items()}
    file_writers = {k: dict(v, plan=norm(v.get("plan"))) if isinstance(v, dict) and v.get("plan") else v
                    for k, v in (writers.get("files") or {}).items()}
    plans[me] = CG.seen_at(pf, to)                      # (relative and absolute: either may move, R-FX18-2)
    rows_before = set(managed_rows), {k: list(v) for k, v in row_writers.items()}   # if the table can't be written
    files_before = set(managed_files), dict(file_writers)
    pub_target = f"{mode}:{CG.project_key(base, to)}"
    mine = {_pk(it.get("name")) for it in items}

    def folder_of(w):
        """Where plan w is now, or None: its folder is gone (or holds another plan)."""
        return CG.found_at(plans.get(w), to, w) if w != "?" else None
    gone = sorted(w for w in {p for v in row_writers.values() for p in v} | {v.get("plan") for v in file_writers.values()
                                                                             if isinstance(v, dict)}
                  if w and w not in (me, "?") and folder_of(w) is None)
    freed = set()                                       # rows --forget-missing-plans hands on this run: this plan
    if forget_missing and gone:                         # may change them. The person says those plans are no more: their rows are kept
        for k in list(row_writers):                     # as rows of the library's own (not ecadlib's to change or prune)
            left = [p for p in row_writers[k] if p not in gone]
            if not left:
                freed.add(_pk(k))
                managed_rows.difference_update({m for m in managed_rows if _pk(m) == _pk(k)})
                del row_writers[k]
            else:
                row_writers[k] = left
        for k, v in list(file_writers.items()):
            if isinstance(v, dict) and v.get("plan") in gone:
                file_writers[k] = dict(v, plan=me)
        forgotten = [(plans.get(w) or {}).get("path") or w for w in gone]
        for w in gone:
            plans.pop(w, None)
        gone = []
    else:
        forgotten = []

    def writers_of(pn):
        w = {p for k, v in row_writers.items() if _pk(k) == _pk(pn) for p in v}
        if not w and managed(pn) and own_lg is not None and own_lg.published(pn, pub_target):
            w = {me}
        return w

    def other_plans(pn):
        """The other plan folders that released row pn here (["?"]: a row ecadlib wrote, plan not recorded); [] when
        the row is only this plan's, or not ecadlib's (a row made by hand is the person's own)."""
        if not managed(pn):
            return []
        w = writers_of(pn)
        if not w:
            return [] if _pk(pn) in mine else ["?"]
        return sorted(w - {me})

    def disagree(pn, own, kinds=("symbols", "footprints"), identity=False):
        """other_plans(pn) less the plans whose ledger head of pn is this plan's release `own` (its head of the item
        being synced): the same drawings (kinds) and, with identity, the same part. A plan that can't be read agrees
        with nothing."""
        out = []
        for w in other_plans(pn):
            f = folder_of(w)
            lw = LG.Ledger(f) if f is not None else None
            if not (lw is not None and lw.exists() and own_lg is not None and own and CG.heads_agree(
                    own_lg, own, lw, CG.head_of(lw, pn), kinds, identity)):
                out.append(w)
        return out
    def edited(rel, dst, src, d, ref):
        """Is the library file `dst`, whose .ecadstate is missing, not the file ecadlib wrote (X5)? No record knows its
        bytes, Altium did not build it from the recipe beside it, and its drawing is not the one ecadlib writes there: it
        may be someone's work, so it is theirs."""
        sha = _sha256(dst.read_bytes())
        fw = file_writers.get(rel)
        if isinstance(fw, dict) and fw.get("sha256") == sha or own_lg is not None and own_lg.has_bytes(sha) or AN.is_build(dst):
            return False
        was = _drawing(dst, d, ref)
        return was is None or was != _drawing(src, d, ref)
    users = {}                                          # model file -> Part Numbers of the rows that use it
    file_refs = {}                                      # model file, any case -> [(Part Number, the Ref its row names)]
    for t, (_, rows) in tables.items():
        for r in rows:
            for _, d, w in KINDS:
                try:
                    if r.get(f"{w} Ref"):
                        users.setdefault(f"{d}/{AL.file_stem(r[f'{w} Ref'])}.{d}", []).append(r.get("Part Number", ""))
                        file_refs.setdefault(f"{d}/{AL.file_stem(r[f'{w} Ref'])}.{d}".casefold(), []).append(
                            (r.get("Part Number", ""), str(r[f"{w} Ref"])))
                except (ValueError, TypeError, AttributeError):
                    pass
    in_plan = {}
    for it in items:
        in_plan.setdefault(str(it.get("name") or "").casefold(), it)

    def model_taken(it, k, d, w, rel, ref, src):
        """Why the item's model file may not be written as `rel`: the table has another part's row on that file under
        another name ('A/B' and 'A_B' are both A_B.SchLib; 'SYM' and 'sym' are one file on Windows), and the file to
        write does not hold that part's drawing, so its row would name an entry that is gone. Within one run the
        first item wins (`copied`, `folded`); this is the same rule against a part synced by an earlier run, whatever
        the order of the plan. A row this run rewrites onto the same model (a shared symbol renamed in the plan) or
        onto another file is no such claim. None: free."""
        theirs = [(pn, oref) for pn, oref in file_refs.get(rel.casefold(), ())       # the same Ref: one shared model
                  if _pk(pn) != _pk(it["name"]) and oref != ref]
        if not theirs:
            return None
        try:
            names = {str(c["name"]).upper() for c in (AL.read_schlib(src)[1] if d == "SchLib" else AL.read_pcblib(src))}
        except Exception:                               # unreadable: the read-back below says so
            return None
        for pn, oref in theirs:
            try:
                o_rel, stored = f"{d}/{AL.file_stem(oref)}.{d}", AL.lib_name(oref).upper()
            except ValueError:                          # typed into the workbook: names no file ecadlib wrote
                continue
            if o_rel == rel and stored in names:        # the file to write holds that drawing too
                continue
            other = in_plan.get(_pk(pn))
            if other is not None and other.get("status") == "ready":
                now = (other.get(k) or {}).get("ref")
                try:
                    moves = bool(now) and (now == ref or f"{d}/{AL.file_stem(now)}.{d}".casefold() != rel.casefold())
                except ValueError:
                    moves = False
                if moves and not RC.publish_problems(other, base, rules):
                    continue                            # its row is rewritten by this run: onto this model, or away
            return (f"{rel} is also the file of the {w.lower()} {oref!r} of {pn}, a part already in this library "
                    f"(the names {oref!r} and {ref!r} give one file name), and this part's file does not hold it: not "
                    f"replaced, as {pn} would lose its {w.lower()}; rename one of them")
        return None

    def plans_text(ps):
        named = [(plans.get(p) or {}).get("path") or p for p in ps if p != "?"]
        stale = [(plans.get(p) or {}).get("path") or p for p in ps if p in gone]
        text = ", ".join(named) if named else "a plan folder not recorded"
        if stale:                                       # its folder is gone: say so, and how to clear its claim
            text += (f"; {', '.join(stale)} is not found from here, at its path from this library folder or its "
                     "full path: if that plan folder or this library folder was renamed or moved, run that plan's "
                     "dblib-sync once from where it is now; only if it no longer exists, run this dblib-sync with --forget-missing-plans")
        return text
    where = {}
    for t, (_, rows) in tables.items():                 # the first row of a Part Number is its row (EXP-79: the rest
        for r in rows:                                  # are reported as duplicates below)
            where.setdefault(_pk(r.get("Part Number")), t)
    results, written, removed, copied, failed, prune_steps, warned = [], [], [], {}, {}, set(), []
    row_changed = set()                                 # parts whose table row this run adds, changes or moves
    for w in forgotten:
        results.append({"name": w, "action": "forgotten", "table": "", "kind": "plan",
                        "detail": "that plan folder is gone (--forget-missing-plans): its claim was dropped; the rows "
                                  "it alone released are kept as the library's own"})
    folded = {}                                         # rel.casefold() -> rel: Windows shares ignore case
    sheets = sheet_names(items, tables)
    seen = {}
    staged = {}                                         # released sources checked against the ledger (stage)
    lg = None
    if stage is not None:
        lg = LG.Ledger(CG.lib_folder(plan if isinstance(plan, (str, Path)) else base))

    def find(pn, t):
        rows = tables.get(t, ([], []))[1]
        return next((r for r in rows if _pk(r.get("Part Number")) == _pk(pn)), None)

    near, stays, tied, over, wrote_ = {}, {}, {}, {}, {}        # what is said about the person's cells (_yours)

    def fit(want, t, hdr):
        """The row `want` under the headings sheet t has (hdr); one it lacks is a column ecadlib makes. A heading that
        differs from ecadlib's only in case and that ecadlib did not make is a person's column: nothing is written there."""
        by, out = {}, XE.Row()
        for c in hdr:
            by.setdefault(c.casefold(), c)
        for n, v in want.items():
            c = by.setdefault(n.casefold(), n)
            if c not in hdr and c not in COLUMNS:
                made.setdefault(table_key(t), set(released)).add(c)
            elif c != n and not own_col(t, c):
                if v:
                    near[(t, c)] = n
                continue
            if c not in out or (v and not out[c]):
                out[c] = v
        return out

    def wrote(pn):
        """{column, case-folded: the texts ecadlib wrote there for part pn}, one per revision released by the plans whose row
        it is, under the name the row has too (SS34, renamed to ss34). Any other text in its cells is a person's, as far as is known."""
        if pn not in wrote_:
            wrote_[pn] = {}
            for lg in [own_lg, *(LG.Ledger(f) for f in map(folder_of, other_plans(pn)) if f is not None)]:
                for n in {pn, there.get(_pk(pn), {}).get("Part Number") or pn} if lg is not None and lg.exists() else ():
                    for c, v in (x for e in lg.releases(n) for x in plan_row({**(e.get("item") or {}), "name": n}, rules).items()):
                        wrote_[pn].setdefault(c.casefold(), set()).add(v)
        return wrote_[pn]

    def hand(pn, cur, cols):
        """Which of the cells `cols` of ecadlib's row pn hold something ecadlib did not write there."""
        return [c for c in cols if cur.get(c) and cur[c] not in wrote(pn).get(c.casefold(), ())]

    def row_update(cur, it, want, t):
        """The row `cur` of sheet t as the plan item writes it, and the columns that change. What a person wrote in a
        column of their own stays."""
        new, want = cur.copy(), fit(want, t, cur)
        cleared = {param_name(c, rules).casefold() for c in it.get("cleared", [])}
        for c in new:
            if c.casefold() in cleared:
                new[c] = ""
        for c in [c for c in new if c not in KEY_COLUMNS and param_name(c, rules) != c and param_name(c, rules) in want]:
            new[c] = ""                                     # ecadlib's own name of a field the house name now carries:
        new.update(want)                                    # never a second, stale value of it
        changed = [c for c in new if str(new.get(c, "")) != str(cur.get(c, ""))         # (typed anew in Excel, it is no text)
                   or isinstance(cur.get(c), Kept) and not isinstance(new[c], Kept)]
        for c in hand(it["name"], cur, [c for c in changed if not own_col(t, c)]):
            if new[c]:
                stays[(t, c, it["name"])] = (cur[c], new[c])
            new[c] = cur[c]
            changed.remove(c)
        return new, changed

    def cross_plan_hold(it):
        """Why the plan item may not change its row, which another plan folder released into this library (R-FL-1,
        R-FX15-1): that plan's part stays the part it is (no identity change in place, as A365 refuses) on the symbol
        and land it released (no Ref / Path change to another drawing). Checked before any file is written. None: free."""
        old_t = where.get(_pk(it["name"]))
        cur = find(it["name"], old_t) if old_t else None
        if cur is None:
            return None
        new, changed = row_update(cur, it, plan_row(it, rules), old_t)
        pn = cur.get("Part Number") or it["name"]
        if not changed or not other_plans(pn):
            return None
        mine_head = CG.head_of(own_lg, it["name"]) if own_lg is not None else None
        from .altium365 import identity_change          # the part it is (A365 refuses the same, in place)
        ident = identity_change({"details": {"parameters": [{"name": k, "value": v} for k, v in cur.items()]}},
                                [{"name": k, "value": v} for k, v in new.items()], rules)
        theirs = disagree(pn, mine_head, kinds=(), identity=True) if ident else []
        if ident and theirs:
            return (f"identity change ({'; '.join(ident)}): the row {cur.get('Part Number')} was released into this "
                    f"library from another plan folder ({plans_text(theirs)}), so it is not made another part in "
                    "place. Give this part another name in this plan, or sync this plan into a library folder of its own")
        moved = []
        for k, d, w in KINDS:
            if f"{w} Ref" not in changed and f"{w} Path" not in changed:
                continue
            src = Path(it[k]["file"])
            src = src if src.is_absolute() else base / src
            old_f = to / str(cur.get(f"{w} Path") or "").replace("\\", "/")
            was = _drawing(old_f, d, cur.get(f"{w} Ref")) if cur.get(f"{w} Path") and old_f.is_file() else None
            if was is None or was != _drawing(src, d, it[k]["ref"]):
                moved.append(f"{w} {cur.get(f'{w} Ref') or '(none)'} -> {new.get(f'{w} Ref')}")
        theirs = disagree(pn, mine_head) if moved else []     # a plan whose head is this release agrees
        if moved and theirs:
            return (f"model change ({'; '.join(moved)}): the row {cur.get('Part Number')} was released into this library "
                    f"from another plan folder ({plans_text(theirs)}) on its own symbol and land, and this plan's is "
                    "another drawing: not changed without that plan's sign-off. Give this part another name in this "
                    "plan, or sync this plan into a library folder of its own")
        return None

    def ours(pn):                                       # ecadlib's row: in the state file, or (that file lost) one this
        return managed(pn) or (own_lg is not None and own_lg.published(pn, pub_target) is not None)    # plan published
    still_in = []                                       # parts not released now whose row an earlier run delivered (X2)

    def left_out(res, action, reasons):
        """The part of `res` is not synced (held, or not ready). A row an earlier run delivered for it stays as it is,
        with its files, as taking a part out of a library is the owner's decision: it is named, never passed over."""
        res["action"], res["detail"] = action, "; ".join(reasons)
        t = where.get(_pk(res["name"]))
        if t is None:
            return
        res["table"] = t
        if ours(res["name"]):
            still_in.append({"name": res["name"], "table": t, "why": list(reasons)})
            theirs = sorted(writers_of(res["name"]) - {me})
            if theirs and me not in writers_of(res["name"]):       # delivered by another plan, which may have it released
                still_in[-1]["from"] = plans_text(theirs)

    for it in items:
        t0 = free(sheets.get(id(it)) or table_of(it))       # Excel sheet names ignore case: Passives = passives
        res = {"name": it["name"], "action": "", "detail": "", "table": next((k for k in tables if table_key(k) == table_key(t0)), empty.get(table_key(t0), t0))}
        results.append(res)
        if it.get("status") == "held":
            left_out(res, "held", it.get("hold_reasons") or ["release check"])
            continue
        if it.get("status") != "ready":
            left_out(res, "skipped", [it.get("status") or "not ready"])
            continue
        missing = [k for k, _, _ in KINDS if not ((it.get(k) or {}).get("file") and (it.get(k) or {}).get("ref"))]
        if missing:                                         # "items without both models are skipped"
            left_out(res, "skipped", ["no " + " / ".join(missing) + " model"])
            continue
        why = RC.publish_problems(it, base, rules, warned=(told := []))    # the release check again, on the files copied now
        if why:
            left_out(res, "held", why)
            res["recheck"] = why
            continue
        warned += told
        if _CTRL.search(it["name"]):
            res["action"], res["detail"] = "error", "the part name has a control character (a line break or tab copied " \
                                                    "from somewhere): rename it"
            continue
        if it["name"].casefold() in seen:                   # Altium Part Numbers ignore case
            res["action"] = "error"
            res["detail"] = f"duplicate part name in the plan (also {seen[it['name'].casefold()]!r}): rename one of them"
            continue
        seen[it["name"].casefold()] = it["name"]
        theirs = find(it["name"], where[_pk(it["name"])]) if _pk(it["name"]) in where else None
        if (theirs is not None and not take_over_rows and _pk(it["name"]) not in freed and not ours(it["name"])
                # (word for word the row ecadlib writes: its own, from a run an older ecadlib did not finish)
                and any(theirs.get(c, "") != v for c, v in fit(plan_row(it, rules), where[_pk(it["name"])], theirs).items() if v)):
            # a row someone typed into the table: not ecadlib's to rewrite, move, mark as its own or (later) prune
            res["action"], res["table"] = "error", where[_pk(it["name"])]
            res["detail"] = (f"a row with the Part Number {theirs.get('Part Number')} is already in the sheet "
                             f"{res['table']} and ecadlib did not write it: the row is left as it is and this part is "
                             "not synced. Rename that row or the part in the plan, or run dblib-sync again with "
                             "--take-over-rows to let ecadlib rewrite the row as its own")
            continue
        why = cross_plan_hold(it)                           # before any file is written for it
        if why:
            res["action"], res["detail"] = "held", why
            if _pk(it["name"]) in where:
                res["table"] = where[_pk(it["name"])]
            continue
        notes, problems = [], []
        for k, d, w in KINDS:                               # model files first: a bad file must not reach the table
            src, ref = it[k]["file"], it[k]["ref"]
            src = Path(src) if Path(src).is_absolute() else base / src
            rel = f"{d}/{AL.file_stem(ref)}.{d}"
            dst = to / rel
            first = rel.casefold() not in folded
            if folded.setdefault(rel.casefold(), rel) != rel:
                problems.append(f"{rel}: same file name as {folded[rel.casefold()]} (the names differ only in case, "
                                "and Windows file names ignore case): rename one of them")
                continue
            if not src.exists():
                problems.append(f"{k} file missing: {src}")
                continue
            if lg is not None:                              # the released revision's bytes, not an edit saved since
                try:
                    src, moved = _released_source(lg, it, src, k, stage, base, staged)
                except OSError as e:                        # no released copy to send: the edit is not sent either
                    problems.append(f"{rel}: changed while this ran and the released copy is missing ({e})")
                    continue
                if moved and moved not in notes:
                    notes.append(moved)
            data = src.read_bytes()
            taken = model_taken(it, k, d, w, rel, ref, src)
            if taken:                                       # nothing written: the part in the library keeps its file
                problems.append(taken)
                if first:                                   # nor its file name (a name differing only in case)
                    del folded[rel.casefold()]
                continue
            if rel in copied:
                if copied[rel] != data:
                    problems.append(f"{rel}: another plan item already wrote different content this run")
                elif rel in failed:                         # same bad file as an earlier item: same error
                    problems.append(failed[rel])
                elif rel in written:
                    notes.append(f"{rel} updated")
                continue
            copied[rel] = data
            n_notes = len(notes)
            try:
                if dst.exists() and dst.read_bytes() == data:
                    if not dry_run:                         # ecadlib's bytes (an earlier run that failed later on
                        written += _copy_recipe(to, src, dst)     # copied them): ecadlib's file
                        managed_files.update(_steps(to, rel))
                        managed_files.add(rel)
                        fw = file_writers.get(rel)
                        file_writers[rel] = {"plan": (fw.get("plan") if isinstance(fw, dict) else "") or me, "sha256": _sha256(data)}
                    continue
                act = AN.replace_action(data, dst, overwrite_edits, save=not dry_run)
                if act == "edited" and own_lg is not None and own_lg.has_bytes(_sha256(dst.read_bytes())):
                    act = "copy"                                # a file this plan released: a run that stopped before its record
                elif (act == "copy" and dst.exists() and not overwrite_edits and rel in managed_files
                        and AN.state_of(dst) is None and edited(rel, dst, src, d, ref)):
                    act = "edited"
                if act == "edited" and AN.state_of(dst) is None:
                    if not dry_run:                             # so that Altium's rebuild leaves it too (altium_native)
                        AN.mark_edited(dst)
                    notes.append(f"{rel} is not the file ecadlib wrote (its .ecadstate record is missing), so it counts as "
                                 f"{AN.EDITED_NOTE}")
                    continue
                if act == "keep":                               # Altium's build of these same bytes: leave it
                    if not dry_run:
                        managed_files.update(_steps(to, rel))
                        managed_files.add(rel)
                    continue
                if act == "edited":
                    notes.append(f"{rel} {AN.EDITED_NOTE}")
                    continue
                if (dst.exists() and rel not in managed_files and AN.state_of(dst) is None and not overwrite_edits
                        and not (own_lg is not None and own_lg.has_bytes(_sha256(dst.read_bytes())))):
                    # a library of the company's own, not ecadlib's (nor one this plan released, in a run that stopped)
                    problems.append(f"{rel} is already there and was not written by ecadlib: not replaced "
                                    "(rename the part's model, or --overwrite-edits replaces it)")
                    failed[rel] = problems[-1]
                    continue
                mine_head = CG.head_of(own_lg, it["name"]) if own_lg is not None else None
                kind = ("symbols",) if d == "SchLib" else ("footprints",)
                shared = [pn for pn in users.get(rel, ()) if other_plans(pn)] if dst.exists() else []
                if shared and _drawing(dst, d, ref) is not None and _drawing(dst, d, ref) == _drawing(src, d, ref):
                    managed_files.add(rel)                      # the same drawing (a rebuild's other bytes): theirs
                    continue                                    # stays as it is (no rewrite back and forth)
                clash = {pn: disagree(pn, mine_head, kind) for pn in shared}
                clash = {pn: v for pn, v in clash.items() if v}     # (a plan whose head is this drawing agrees)
                if clash:                                       # another plan's released parts use the file here
                    wrote = (file_writers.get(rel) or {}).get("plan")
                    wrote = (plans.get(wrote) or {}).get("path") or wrote if wrote != me else None
                    problems.append(
                        f"{rel} is also the {w.lower()} of {', '.join(sorted(clash))}, which another plan folder "
                        f"released into this library ({plans_text(sorted({p for v in clash.values() for p in v}))}"
                        f"{'; the file was last written from ' + wrote if wrote else ''}), and this "
                        "part's file is different: not replaced, as that would change their land or symbol without "
                        "their sign-off. Give this part's model another name, sync each plan folder into a library "
                        "folder of its own, or (if that plan no longer has them) run its dblib-sync with --prune")
                    failed[rel] = problems[-1]
                    continue
                notes.append(f"{rel} {'updated' if dst.exists() else 'added'}")
                if not dry_run:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.tmp")
                    tmp.write_bytes(data)
                    err = _readback(tmp, d, ref)
                    if err:
                        tmp.unlink()
                        problems.append(err)
                        failed[rel] = err
                        notes.pop()
                        continue
                    FS.replace(tmp, dst)
                    file_writers[rel] = {"plan": me, "sha256": _sha256(data)}
                    # what Altium rebuilds the file from (ecadlib.altium_native): svn needs it too
                    written += _copy_recipe(to, src, dst)
                    managed_files.update(_steps(to, rel))       # its STEP files are ecadlib's too: --prune removes them
                else:
                    err = _readback(src, d, ref)
                    if err:
                        problems.append(err)
                        failed[rel] = err
                        continue
                written.append(rel)
            except PermissionError:                         # Windows: the file is open (locked) in Altium or another
                dst.with_name(f"{dst.name}.{os.getpid()}.tmp").unlink(missing_ok=True)   # program: this part is skipped, the others sync
                err = (f"{rel} could not be read or replaced: it is open in Altium or another program. "
                       "Close it there (or wait for Altium's build to finish), then run this again")
                problems.append(err)
                failed[rel] = err
                del notes[n_notes:]
        if problems:
            res["action"], res["detail"] = "error", "; ".join(problems + notes)
            continue
        want, t = plan_row(it, rules), res["table"]
        old_t = where.get(_pk(it["name"]))
        cur = find(it["name"], old_t) if old_t else None
        if cur is None:
            hdr, rows = tables.setdefault(t, ([], []))
            want = fit(want, t, hdr)
            rows.append(spelled(want, add_columns(hdr, want)))
            where[_pk(it["name"])] = t
            row_changed.add(it["name"])
            res["action"], res["detail"] = "added", "; ".join(notes)
            own_row(it["name"])
            continue
        new, changed = row_update(cur, it, want, old_t)
        over.update({(it["name"], c): (cur[c], new[c]) for c in hand(it["name"], cur, changed)})
        if old_t != t and cur.at and (why := book.tied(cur.at[0]).get(cur.at[1])):      # (in place: the note, the formula is there)
            tied[it["name"]] = (old_t, t, "" if t in tables else f" (make it, with the first line of the sheet {old_t})", why)
            res["table"] = t = old_t
        if old_t != t:                                      # category changed: move the row, the person's cells with it
            tables[old_t][1].remove(cur)
            hdr, rows = tables.setdefault(t, ([], []))
            row = fit({c: v for c, v in new.items() if own_col(old_t, c)}, t, hdr)
            row.update({c: v for c, v in new.items() if not own_col(old_t, c)})
            row.at = new.at
            rows.append(spelled(row, add_columns(hdr, row)))
            where[_pk(it["name"])] = t
            notes.insert(0, f"moved from {old_t}")
        elif changed:
            hdr, rows = tables[t]
            add_columns(hdr, new)
            rows[rows.index(cur)] = new
        if changed:
            notes.insert(0, "row: " + ", ".join(changed))
        if changed or old_t != t:
            row_changed.add(it["name"])
        # a library kept as changed in Altium is a note, not an update: nothing was written for it
        res["action"] = "updated" if any(not n.endswith(AN.EDITED_NOTE) for n in notes) else "up_to_date"
        res["detail"] = "; ".join(notes)
        own_row(it["name"])

    def take_out(rows, r):
        rows[:] = [x for x in rows if x is not r]       # (two rows may be alike: this one)
        over.update({(r.get("Part Number", ""), c): (r[c], None) for c in hand(r.get("Part Number", ""), r, r)})

    # rows and model files the plan no longer has
    plan_names = {_pk(it["name"]) for it in items}
    for t, (_, rows) in tables.items():
        for r in list(rows):
            pn = r.get("Part Number", "")
            if _pk(pn) in plan_names:
                cur = find(pn, where[_pk(pn)]) if _pk(pn) in where else None
                if cur is None or r is cur:
                    continue
                res = {"name": pn, "action": "duplicate", "table": t, "kind": "row",     # a copy-paste in Excel: Altium
                       "detail": f"a second row for this Part Number (ecadlib keeps the one in {where[_pk(pn)]} up to date)"}
                if prune and managed(pn):                                     # lists the part twice
                    take_out(rows, r)
                    res["action"] = "removed"
                else:
                    res["detail"] += "; kept" + (" (--prune deletes it)" if managed(pn) else "")
                results.append(res)
                continue
            res = {"name": pn, "action": "not_in_plan", "detail": "", "table": t, "kind": "row"}
            if not managed(pn):
                res["detail"] = "not written by ecadlib: kept"
            elif prune and writers_of(pn) - {me}:          # another plan folder's part too: its own sync prunes it
                for k in [k for k in row_writers if _pk(k) == _pk(pn)]:
                    row_writers[k] = [p for p in row_writers[k] if p != me]
                res["detail"] = (f"released here from another plan folder ({plans_text(sorted(writers_of(pn) - {me}))}): "
                                 "kept (that plan's dblib-sync --prune removes it)")
            elif prune:
                take_out(rows, r)
                managed_rows.difference_update({m for m in managed_rows if _pk(m) == _pk(pn)})
                for k in [k for k in row_writers if _pk(k) == _pk(pn)]:
                    del row_writers[k]
                res["action"] = "removed"
            elif writers_of(pn) - {me}:
                res["detail"] = (f"released here from another plan folder ({plans_text(sorted(writers_of(pn) - {me}))}): "
                                 "kept")
            else:
                res["detail"] = "kept (--prune deletes it)"
            results.append(res)
    used = set()
    for t, (_, rows) in tables.items():
        for r in rows:
            for _, d, w in KINDS:
                ref = r.get(f"{w} Ref")
                if not ref:
                    continue
                try:
                    used.add(f"{d}/{AL.file_stem(ref)}.{d}")
                except ValueError as e:     # typed into the workbook: names no file ecadlib wrote; the row is kept
                    results.append({"name": r.get("Part Number", ""), "action": "error", "table": t, "kind": "row",
                                    "detail": f"{w} Ref {ref!r}: {e} in the workbook (row kept)"})
    doomed = []                                         # what --prune takes out: (file, it and what goes with it, its result)
    for _, d, _ in KINDS:
        for f in sorted((to / d).glob(f"*.{d}")) if (to / d).is_dir() else []:
            rel = f"{d}/{f.name}"
            if rel in used or rel in copied:
                continue
            res = {"name": rel, "action": "not_in_plan", "detail": "", "table": "", "kind": "file"}
            if rel not in managed_files:
                res["detail"] = "not written by ecadlib: kept"
            elif prune:
                res["action"] = "removed"
                # its recipe (else Altium's rebuild would make a file put here later from the recipe of the one
                # pruned) and its .ecadstate go too; svn added both, so they are `svn delete`d with it
                doomed.append((rel, [rel] + [f"{rel}{ext}" for ext in (AN.EXT, AN.STATE_EXT) if (to / f"{rel}{ext}").is_file()], res))
                prune_steps.update(_steps(to, rel))
            else:
                res["detail"] = "no row uses it; kept (--prune deletes it)"
            results.append(res)
    # the pruned footprints' STEP folders (ecadlib_3d/<stem>_<k>/): only files this tool wrote and no kept library
    # names; a folder is removed only once empty, so anything the user put there stays (and keeps the folder)
    going = {rel for rel, _, _ in doomed}
    keep = {s for _, d, _ in KINDS if d == "PcbLib" and (to / d).is_dir()
            for f in (to / d).glob(f"*.{d}") if f"{d}/{f.name}" not in going for s in _steps(to, f"{d}/{f.name}")}
    for rel in sorted(prune_steps - keep):
        if rel in managed_files and (to / rel).is_file():
            results.append({"name": rel, "action": "removed", "detail": "STEP model of a pruned footprint", "table": "",
                            "kind": "3d"})
            doomed.append((rel, [rel], results[-1]))
        else:
            managed_files.discard(rel)
    managed_files |= {w for w in written if not w.endswith((AN.EXT, AN.STATE_EXT)) and "/ecadlib_3d/" not in w}
    had = {table_key(t) for t in old}
    tables = {t: v for t, v in tables.items() if v[1] or table_key(t) in had}  # never create an empty sheet

    # parts table, DbLib file, state: only rewritten when their content changes
    out = {"results": results, "written": written, "removed": removed, "dblib": str(lib), "xlsx": str(xlsx), "mode": mode,
           "dry_run": dry_run}
    locked = []                                         # the table / DbLib files another program held open
    def put(rel, text=None, writer=None, data=None):
        if not dry_run:
            to.mkdir(parents=True, exist_ok=True)
            try:                                        # atomic: a failed write leaves the old file whole
                if writer:
                    writer()
                else:
                    FS.write_bytes_atomic(to / rel, data if data is not None else text.encode("utf-8"))
            except PermissionError:                     # Windows: open in Altium (its DbLib connection) or Excel,
                if rel == STATE:                        # still, after the retries
                    raise
                locked.append(rel)
                return False
        written.append(rel)
        return True
    def record(rows, row_w, files, file_w):
        """ecadlib_sync.json: ecadlib's rows and files, and which plan folder wrote each row and model file (and the
        file's sha256): an older ecadlib ignores that key."""
        st, low = {"rows": sorted(rows), "files": sorted(files)}, {_pk(m) for m in rows}
        wr = {"rows": {k: v for k, v in sorted(row_w.items()) if v and _pk(k) in low},
              "files": {k: v for k, v in sorted(file_w.items()) if k in files}}
        named = {p for v in wr["rows"].values() for p in v} | {v.get("plan") for v in wr["files"].values() if isinstance(v, dict)}
        wr["plans"] = {k: v for k, v in sorted(plans.items()) if k in named}
        cols = {t: sorted(c for c in h if c not in COLUMNS and own_col(t, c)) for t, (h, _) in sorted(tables.items())}
        if cols := cols or state.get("columns"):        # (no tables here: the workbook is open in Excel, or no part was ever ready)
            st["columns"] = cols
        return {**st, "writers": wr} if wr["rows"] or wr["files"] else st

    st_bytes = lambda st: (json.dumps(st, indent=1) + "\n").encode("utf-8")
    table_changes = bool(tables) and (tables != old or bool(row_changed) or not xlsx.exists())    # (a number is equal to its text)
    if (table_changes or doomed) and not dry_run:
        to.mkdir(parents=True, exist_ok=True)       # first the record of what is about to be: all that was and will be
        new = managed_rows - rows_before[0]         # ecadlib's, so nothing of it is taken for a person's after a stop
        st = record(managed_rows | rows_before[0], {**rows_before[1], **row_writers},
                    managed_files | files_before[0], {**files_before[1], **file_writers})
        st["unfinished"] = {r["Part Number"]: {c: r.get(c, "") for c in LINK_COLUMNS}
                            for _, rows in tables.values() for r in rows if r.get("Part Number") in new}
        if from_legacy:
            st["renamed"] = {f.name: _sha256(f.read_bytes()) for f in legacy}
        FS.write_bytes_atomic(statef, st_bytes(st))
    if table_changes:
        data, tables, lost, emptied = change_tables(book, old, tables, xlsx.name) if book is not None else (None, tables, [], {})
        copy = None

        def write():
            nonlocal copy
            if data is None:
                return write_xlsx(xlsx, tables)
            if over or lost:
                copy = XE.keep_copy(old_xlsx if from_legacy else xlsx)
            try:
                FS.write_bytes_atomic(xlsx, data)
            except OSError:
                if copy:
                    copy.unlink(missing_ok=True)
                raise
        if not put(xlsx.name, writer=write):
            # the rows are not in the table: the state keeps the rows it had (so --prune still knows ecadlib's), and
            # no part whose row this run changes counts as synced; the model files written stay (and are recorded)
            managed_rows, row_writers = rows_before
            why = (f"{xlsx.name} (the DbLib table) is open in Altium or Excel, so its rows were not written: close it "
                   "there (in Altium, close the DbLib or the project that uses it) and sync again")
            for r in results:
                if (r.get("kind", "part") == "part" and r["name"] in row_changed and r["action"] in ("added", "updated")) \
                        or (r.get("kind") == "row" and r["action"] == "removed"):
                    r["action"], r["detail"] = "error", "; ".join(filter(None, [why, r.get("detail")]))
            tables = {}                                 # nor the .csv / DbLib for rows that are not there
        else:
            theirs = [f"{pn}: {c} {str(v)[:60]!r}" + (", which goes with its row" if n is None else "") for (pn, c), (v, n) in over.items()] + [
                f"{pn}: {XE.shown(c.value)[:60]!r} in a column Altium does not read, which goes with its row" for pn, c in lost]
            told = [f"{xlsx.name}: the plan writes over text that is not from ecadlib, as far as it knows ({_some(theirs)})",
                    f"the workbook as it was is kept beside it as {copy.name}" if copy else "a real sync keeps the workbook as it is now beside it"
                    ] if theirs else []
            told += [f"in the sheet {t} the lines of the rows that went are empty now ({_some([str(r) for r in rs])}): something there goes by its lines "
                     "(a formula, a note, a link, a rule, a picture, a table). Delete them in Excel, which moves the rest along" for t, rs in emptied.items()]
            blank = sorted(t for t in tables if book is not None and {o for o in book.blank if table_key(o) == table_key(t)})
            if blank:
                told.append(f"{xlsx.name}: open it in Excel and save it there once: the formulas in the sheet {', '.join(blank)} have to be "
                            "worked out again, and Altium shows their results only then")
            if told:
                out["warning"] = "; ".join(told)
    if tables:
        ct = csv_text(tables)
        if not csvf.exists() or csvf.read_bytes().decode("utf-8", "replace") != ct:
            put(csvf.name, ct)
    for rel, files, res in doomed:                  # now the table no longer names them (if it could be written)
        if xlsx.name in locked:
            res["action"], res["detail"] = "error", why
            continue
        try:
            for f in files:
                if not dry_run:
                    (to / f).unlink(missing_ok=True)
                removed.append(f)
        except PermissionError:
            res["action"], res["detail"] = "error", (f"{rel} could not be deleted: it is open in Altium or another program. "
                                                     "Close it there, then run this again with --prune")
            continue
        managed_files.discard(rel)
        for folder in ((to / rel).parent, (to / rel).parent.parent) if res["kind"] == "3d" and not dry_run else ():
            if folder.name != "PcbLib" and folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()                      # svn added it (svn add --parents, with its folders): svn deletes them
                removed.append(folder.relative_to(to).as_posix())

    url = svn_url or (svn_info(to, runner, which) if mode == "svndblib" else None)
    win = win_folder(win_dir)
    extra = (("SVNRepositoryURL", url or ""), ("FileRepositoryIsRelative", "0")) if mode == "svndblib" else ()
    links = dict(conn_str=excel_connection(win / xlsx.name), db_type="Microsoft Excel", db_path=xlsx.name,
                 relative=True, search_path=f"{url}/SchLib;{url}/PcbLib" if url else "", extra=extra)
    override = {"LibraryDatabaseType", "LibraryDatabasePath", "DatabasePathRelative"}
    if win_dir or legacy:                           # else keep a connection set in Altium's DbLib editor
        override.add("ConnectionString")
    if url:
        override |= {"SVNRepositoryURL", "LibrarySearchPath"}
    # keep the \r\n, and the encoding a DbLib saved by Altium's editor has (ANSI, or UTF-8 / UTF-16 with a BOM)
    cur_text, db_enc = read_ini_text(lib) if lib.exists() else ("", "utf-8")
    if tables:
        text = dblib_update(cur_text, {t: h for t, (h, _) in tables.items()}, links, override)
        if text != cur_text:
            try:
                data = text.encode(db_enc)
            except UnicodeEncodeError:                # a new table / column name the ANSI code page can't hold
                data = text.encode("utf-8-sig")
            if not put(lib.name, data=data):
                # Altium shows the tables the .DbLib lists: a part in a sheet it does not list yet is not in the library
                listed = {table_key(_kv(b).get("TableName", "")) for n, b in _sections(cur_text) if re.fullmatch(r"Table\d+", n)}
                for r in results:
                    if r.get("kind", "part") == "part" and r["action"] in ("added", "updated", "up_to_date") \
                            and table_key(r["table"]) not in listed:
                        r["action"], r["detail"] = "error", "; ".join(filter(None, [
                            f"{lib.name} is open in Altium, so its new table {r['table']} is not in it and Altium does not show "
                            "this part yet: close it there and sync again", r.get("detail")]))
        cur_text = text
    db = next((s for s in _sections(cur_text) if s[0] == "DatabaseLinks"), ["", []])
    url = url or _kv(db[1]).get("SVNRepositoryURL") or None      # the one already in the file
    if mode == "svndblib" and not url:
        out["warning"] = "; ".join(filter(None, [out.get("warning"), "no SVN repository URL (pass --svn-url, or sync "
                                                                     "into an svn working copy)"]))
    if locked:
        out["locked"] = locked
        out["warning"] = "; ".join(filter(None, [out.get("warning"), *(
            f"{f} is open in Altium or Excel, so it was not updated: close it there and sync again"
            for f in locked if f != xlsx.name)] + ([why] if xlsx.name in locked else [])))
    if tables and legacy:                           # the ASCII-named workbook replaces them
        for f in legacy:
            if f.suffix == ".xlsx" and not from_legacy and (state.get("renamed") or {}).get(f.name) != _sha256(f.read_bytes()):
                # not what this run (or one stopped before it got here) read: someone's edits may be in it
                results.append({"name": f.name, "action": "not_in_plan", "table": "", "kind": "file",
                                "detail": f"an older ecadlib's workbook, not merged ({fname}.xlsx is the one Altium "
                                          "reads): kept; move what you need from it, then delete it"})
                continue
            removed.append(f.name)
            results.append({"name": f.name, "action": "removed", "detail": f"renamed to {fname}{f.suffix}",
                            "table": "", "kind": "file"})
            if not dry_run:
                f.unlink()
    if tables and not dry_run:                      # the third-party terms (KiCad CC-BY-SA, EasyEDA credit) go with
        from .librarian import write_notice         # the library, as kicad-export's do; a NOTICE.txt of yours is kept
        nf = to / "NOTICE.txt"
        before = nf.read_bytes() if nf.is_file() else None
        if write_notice(to, items) and nf.read_bytes() != before:
            written.append(nf.name)
    st = record(managed_rows, row_writers, managed_files, file_writers)
    if st != {"rows": sorted(state.get("rows", [])), "files": sorted(state.get("files", [])),
              **({"writers": state["writers"]} if state.get("writers") else {}),
              **{k: state[k] for k in ("columns", "unfinished", "renamed") if state.get(k) is not None}}:
        put(STATE, data=st_bytes(st))
    elif not dry_run and statef.exists() and statef.read_bytes() != st_bytes(st):
        FS.write_bytes_atomic(statef, st_bytes(st))     # (the run is finished: the record it began with, again)
    if yours := _yours({t: v for t, v in (book.twins if book is not None else {}).items() if t in old}, near, stays, tied) + [
            f"the .DbLib cannot name a column with a line break or a '|' in its heading, so Altium does not get {_some([repr(c) for c in cs])} "
            f"of the sheet {t}: rename them if you want them there" for t, (h, _) in tables.items() if (cs := [c for c in h if _CUT.search(c)])]:
        out["warning"] = "; ".join(filter(None, [out.get("warning"), *yours]))
    out["svn_url"] = url
    out["kept_edits"] = sorted({n for r in results for n in r["detail"].split("; ") if n.endswith(AN.EDITED_NOTE)})
    if still_in:                                    # said on every run until it is released or its row is gone
        out["held_in_library"] = still_in
        head, lines, how = held_lines(still_in, lib, xlsx, plan if isinstance(plan, (str, Path)) else None)
        out["held_note"] = f"{head}: {' '.join(lines)} {how[0].upper()}{how[1:]}."
        out["warning"] = "; ".join(filter(None, [out.get("warning"), out["held_note"]]))
    from .parity import paste_note
    if less := paste_note(warned):
        out["less_paste"] = less
    if not dry_run:
        done = {r["name"] for r in results if r.get("action") in ("added", "updated", "up_to_date")}
        CG.record_publish(base, items, f"{mode}:{CG.project_key(base, to)}", ok=lambda it: it["name"] in done)
    return out


def _some(xs, n=3):
    return "; ".join(xs[:n]) + (f"; and {len(xs) - n} more" if len(xs) > n else "")


def _yours(twins, clash, stays, tied):
    """What to say about columns a person made in ecadlib's sheets under a name ecadlib writes too: they are left as they are
    (review of 2026-12-22). twins {sheet: [(theirs, ecadlib's)]}; clash {(sheet, theirs): ecadlib's}; stays {(sheet,
    column, part): (what is there, what the plan says)}; tied {part: (its sheet, its category's, how to make that one, why its row
    stays)}."""
    out = [f"the sheet {t} has the columns {n!r} and {c!r}: Altium does not tell them apart and reads only the left one. ecadlib keeps {n!r} "
           f"up to date: rename {c!r} if it is yours (delete it if an older ecadlib wrote it) and sync again" for t, cs in twins.items() for c, n in cs]
    out += [f"the sheet {t} has your column {c!r}, and Altium does not tell that name from {n!r}, which ecadlib writes. Your column is left as it "
            f"is and {n!r} is not written: rename yours (or call it {n!r}, if ecadlib is to fill it) and sync again" for (t, c), n in clash.items()]
    cols = {}
    for (t, c, pn), (v, w) in stays.items():
        cols.setdefault((t, c), []).append(f"{pn}: {str(v)[:60]!r}, the plan says {str(w)[:60]!r}")
    out += [f"the column {c!r} in the sheet {t} is yours, so what you wrote there stays ({_some(rows)}). To have ecadlib write "
            "its own, rename yours and sync again" for (t, c), rows in cols.items()]
    return out + [f"{pn} stays in the sheet {o} (its category is {t} now), as {why} there; ecadlib keeps it up to date. To move it, cut its row "
                  f"in Excel and paste it into the sheet {t}{make}" for pn, (o, t, make, why) in tied.items()]


def held_lines(parts, lib, xlsx, plan=None):
    """What to say about parts that are not released now while the version an earlier run delivered is still in the
    library (out["held_in_library"]) -> (headline, [a line per part], the way out)."""
    from . import messages as M
    from .cliutil import shell_word
    n = len(parts)
    head = (f"{M.plural(n, 'part')} {'is' if n == 1 else 'are'} held now, but the version delivered before is still in "
            f"{Path(lib).name}, where it can be placed")
    lines = [f"{p['name']} (sheet {p['table']}): " + " ".join(e["text"] for e in M.explain_all([M.STATUS.get(w, w) for w in p["why"]]))
             + (f" The row there was released from another plan folder ({p['from']})." if p.get("from") else "")
             for p in parts]
    plan = f"`ecadlib review {shell_word(plan)}`" if plan else "`ecadlib review`"
    return head, lines, (
        f"nothing was taken out, that is your decision. To release a part, go through it with {plan} and sync again. To "
        f"take one out, delete its row in {Path(xlsx).name} (placed parts lose their library link) and sync again; "
        "`ecadlib dblib-sync --prune` deletes the model files no other row uses too")


def print_held(t, parts, lib, xlsx, plan=None):
    """held_lines on a terminal (term.Term t): a line per part, then the way out."""
    head, lines, how = held_lines(parts, lib, xlsx, plan)
    t.note(head + ":")
    for ln in lines:
        t.wrap(ln, 4)
    t.wrap(f"fix: {how}", 2)


def _drawing(path, d, ref):
    """Fingerprint digest of the drawing `ref` in library file path (d: "SchLib" / "PcbLib"): the symbol, or the land,
    its art and 3D model. Two builds of one drawing differ in their bytes (OLE timestamps), not here. None: unreadable."""
    from . import fingerprint as FP
    try:
        if d == "PcbLib":
            return FP.digest(list(FP.pcblib(path, ref)))
        _, entries = AL.read_schlib(path)
        return FP.digest(FP.altium_symbol(FP._pick_named(entries, ref, "symbol"))[0])
    except Exception:                                   # unreadable or another entry: not the same drawing
        return None


def _sha256(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def summary(out):
    n = {}
    for r in out["results"]:
        n[r["action"]] = n.get(r["action"], 0) + 1
    still = len(out.get("held_in_library") or [])
    return ", ".join(f"{v} {k}" for k, v in sorted(n.items())) + (
        f"; {still} held now but still in the library from before" if still else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sync a plan.json into an Altium .DbLib / .SVNDbLib library folder")
    ap.add_argument("plan", help="plan.json from `ecadlib librarian` or `ecadlib altium365 plan`")
    ap.add_argument("--to", required=True, help="library folder (for --svn: an svn working copy)")
    ap.add_argument("--svn", action="store_true", help="write an .SVNDbLib (SVN Database Library) instead of a .DbLib")
    ap.add_argument("--name", default="ecadlib", help="base name of the .DbLib/.SVNDbLib, and (in ASCII) of the .xlsx and .csv")
    ap.add_argument("--prune", action="store_true", help="delete rows and model files (written by ecadlib) no longer in the plan")
    ap.add_argument("--win-dir", help=r"Windows folder the library lives in, for the Excel connection string (default C:\ecadlib\library; Altium finds the workbook relative to the DbLib either way)")
    ap.add_argument("--svn-url", help="repository URL of --to (default: from `svn info`)")
    ap.add_argument("--commit", action="store_true", help="svn add/commit the changed files (needs svn on PATH and a working copy)")
    ap.add_argument("-m", "--message", default="ecadlib dblib-sync", help="svn commit message")
    ap.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    ap.add_argument("--overwrite-edits", action="store_true",
                    help="replace library files someone changed in Altium since ecadlib's copy was built there")
    ap.add_argument("--forget-missing-plans", action="store_true",
                    help="another plan folder that synced into --to is gone (deleted, not renamed): drop its claim on its "
                         "rows and model files, so this plan may change them (its rows are kept)")
    ap.add_argument("--take-over-rows", action="store_true",
                    help="a row already in the table with a plan part's Part Number, which ecadlib did not write "
                         "(typed in by hand): rewrite it from the plan and treat it as ecadlib's from now on "
                         "(without this the row is left as it is and the part is reported)")
    ap.add_argument("-o", "--out", help="write the JSON report here")
    ap.add_argument("--rules", help="library rules file: house parameter names (default: ecadlib.toml found from the plan)")
    a = ap.parse_args(argv)

    try:
        out = sync(a.plan, a.to, "svndblib" if a.svn else "dblib", a.name, a.prune, a.win_dir, a.svn_url, a.dry_run,
                   rules=a.rules, overwrite_edits=a.overwrite_edits, forget_missing=a.forget_missing_plans,
                   take_over_rows=a.take_over_rows)
    except ValueError as e:                        # a wrong --name, a library folder that isn't ecadlib's kind
        from .cliutil import refuse
        sys.exit(refuse("dblib-sync", e, "check the plan and --to / --name (`ecadlib dblib-sync -h`)"))
    from . import held_out as HO, messages as M, term as TM
    from .cliutil import shell_word
    t = TM.Term()
    rows = []
    for r in out["results"]:
        st = {"added": "ready", "updated": "ready", "unchanged": "skipped", "held": "held", "error": "failed",
              "removed": "info"}.get(r["action"], "info")
        detail = M.explain(r["detail"].removeprefix("held: "))["text"] if r["action"] == "held" else M.clean(r["detail"])
        if r["action"] in ("added", "updated", "unchanged") and not t.verbose:     # (a library left as changed in Altium: always)
            detail = "; ".join(n for n in r["detail"].split("; ") if n.endswith(AN.EDITED_NOTE))
        rows.append([t.status(st, r["action"]), r["table"], r["name"], detail])
    t.table(rows)
    still = out.get("held_in_library") or []
    warning = (out.get("warning") or "").removesuffix(out.get("held_note") or "").removesuffix("; ")
    if warning:
        t.note(M.clean(warning), None)
    if still:
        print_held(t, still, out["dblib"], out["xlsx"], a.plan)
    if out.get("less_paste"):
        t.note(*out["less_paste"])
    if a.dry_run and not t.quiet:
        t.wrap("would write " + (", ".join(out["written"]) or "nothing"), 0)
    if a.svn and not a.dry_run:
        s = svn_step(a.to, out["written"], out["removed"], a.commit, a.message)
        out["svn"] = s
        t.write(f"svn: {s.get('note') or ('committed' if s['ran'] else s.get('error', ''))}")
        if s.get("not_versioned"):
            t.write(f"  deleted here only (svn never added them): {', '.join(s['not_versioned'])}")
        if not s["ran"]:
            for c in s["commands"]:
                t.write(f"  {c}")
    # no ready part and no library there yet: nothing was written, so there is no DbLib to open
    empty = not a.dry_run and not Path(out["dblib"]).exists()
    written = [] if a.dry_run or empty else [(out["dblib"], "open this in Altium (it lists the parts from the .xlsx next to it)")]
    if not a.dry_run and t.verbose:
        written += [(w, "") for w in out["written"]]
    t.summary(f"{summary(out)}" + (" (dry run: nothing written; " + M.plural(len(out["written"]), "file") + " would be)" if a.dry_run else "")
              + (f"; removed {', '.join(out['removed'])}" if out["removed"] else ""),
              written=written,
              next=[(f"ecadlib dblib-sync {shell_word(a.plan)} --to {shell_word(a.to)}", "write it for real")] if a.dry_run else
              HO.next_steps(a.plan, ["held" if r["action"] == "held" else r["detail"] for r in out["results"]]))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        from .fsutil import write_text_atomic
        write_text_atomic(Path(a.out), json.dumps(out, indent=2))
    errors = sum(r["action"] == "error" for r in out["results"])
    if empty and not errors:                       # expected while every part is held: exit 2, as altium-pkg does
        print(f"ecadlib dblib-sync: nothing written: no part in {a.plan} is ready (held parts stay out of the "
              "library), so there is no DbLib to open yet", file=sys.stderr)
        return 2
    if errors or (out.get("svn") or {}).get("error"):
        sys.exit(f"{errors} part(s) failed" + (f"; svn: {out['svn']['error']}" if (out.get("svn") or {}).get("error") else ""))


if __name__ == "__main__":
    sys.exit(main())
