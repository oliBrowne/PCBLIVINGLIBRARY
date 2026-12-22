"""Let Altium Designer build the .PcbLib / .SchLib files itself, through its own scripting API, instead of trusting
ecadlib's byte-level writer (altium_lib) with a format Altium does not document.

    ecadlib altium-native write LIBFOLDER [--out DIR]     collect the build recipes under LIBFOLDER into DIR
                                                          (default LIBFOLDER): ecadlib_build.txt + the script project
    ecadlib altium-native compare LIBFOLDER [--json]      after Altium has built them: read every library Altium saved
                                                          and compare it with its recipe, pad by pad and pin by pin

How it fits together:
  1. Every time ecadlib writes a .PcbLib or .SchLib (altium_lib.write_pcblib / write_schlib), it also writes the same
     content as a plain-text recipe next to it: <file>.ecadbuild. A recipe is a list of primitives (pads, tracks,
     arcs, fills, regions, text, 3D bodies; pins, rectangles, lines, arcs, labels, parameters, the footprint link)
     in Altium's own units, nothing Altium-specific about the file format.
  2. `write` gathers the recipes of a library folder into ecadlib_build.txt (STEP models referenced by a footprint are
     written beside it as files, ecadlib_3d/<footprint>_<n>/<model name>) and writes ecadlib_build.PrjScr + ecadlib_build.pas.
  3. In Altium, File > Run Script > BuildLibrariesInAltium (or the install script's procedures, see altium_pkg) reads
     ecadlib_build.txt and, for each library, opens a new PcbLib / SchLib document, creates every primitive with
     PCBServer / SchServer object factories, and saves the document over the file ecadlib wrote. The file on disk
     is then one Altium itself wrote. It writes ecadlib_build_report.txt: one line per library, OK or FAILED.
  4. `compare` reads those files back and checks them against the recipes (pad designators, positions, sizes,
     holes; pin numbers, names, positions, lengths): proof that what Altium built is what ecadlib meant.
  5. Edits made in Altium are kept. Beside each library, <file>.ecadstate remembers the hash of the bytes ecadlib
     wrote ("source") and of the file Altium built from them ("built"; taken the first time the file on disk differs
     from ecadlib's bytes and still matches its recipe, i.e. after Altium's build). A library whose file is neither
     is one someone changed in Altium: `write` leaves it out of ecadlib_build.txt and dblib-sync / altium-pkg do not
     copy over it (they report it instead); `write --rebuild-all` / overwrite_edits=True replace it anyway. A library
     Altium already built and ecadlib has not changed since is not rebuilt either. The state is kept where libraries
     are copied to (dblib-sync, altium-pkg from a folder: the folder Altium builds in), not where ecadlib writes them;
     libraries with no .ecadstate (written in place, or before this) are built as before.

Recipe format (UTF-8, one primitive per line, fields separated by TAB; PCB lengths in Altium internal units:
1 mil = 10000; schematic lengths in 1/1000 mil; angles in 1/1000 degree; layers as Altium's legacy layer numbers):
  ECADLIB-BUILD 1
  PCBLIB <file name>                        then one or more:
    FOOTPRINT name description height
    PAD designator x y w h rot shape(rect|round|roundrect|octagonal) corner% layer hole hole_shape(round|square|slot)
        slot hole_rot plated(1|0) paste_mode(rule|manual) paste mask_mode mask offset_x offset_y
    TRACK x1 y1 x2 y2 width layer             ARC cx cy r start end width layer
    FILL x1 y1 x2 y2 layer                    REGION layer keepout(0|1) n x1 y1 ... xn yn
    TEXT text x y height stroke rot layer     BODY layer height standoff step_file rx ry rz dz n x1 y1 ...
  SCHLIB <file name>
    SYMBOL name description designator comment parts modes
    PIN part mode number name etype orient x y length show_name show_number hidden inner_edge outer_edge inner outer
        description hidden_net
    RECT part mode x1 y1 x2 y2 width fill     LINE part mode x1 y1 x2 y2 width
    POLYLINE part mode width n x1 y1 ...      POLYGON part mode width fill n x1 y1 ...
    SARC part mode cx cy r start end width    CIRCLE part mode cx cy r width fill
    LABEL part mode x y orientation text      PARAM name value
    DESIGNATOR x y                            COMMENT x y
    FOOTPRINTLINK name
  END                                        closes a PCBLIB / SCHLIB block

The script is written from Altium's scripting references (TR0120 DelphiScript, TR0135 Client/System, the PCB and
Schematic API references) and Altium's own example scripts; ALTIUM_API lists every identifier it calls and where it is
documented. tests/test_altium_native.py checks that the script calls nothing else. Run in Altium Designer 26 on a
real PC before it is trusted: see docs/altium-native.md for the result of that run."""
import argparse, hashlib, json, re, struct, sys
from pathlib import Path

from . import altium_lib as AL

EXT = ".ecadbuild"

# Who is told when ecadlib itself writes a library file and its recipe (change_gate.Guard: a writer's own rewrite is
# told apart from an edit saved meanwhile by another program, which nobody announces). Weak: a dropped guard goes.
import weakref
_LISTENERS = weakref.WeakSet()


def listen(obj):
    """obj.wrote_library(path) is called after each library file ecadlib writes with its recipe (and STEP files)."""
    _LISTENERS.add(obj)


def note_written(lib_path):
    """ecadlib wrote library file lib_path and its recipe now: tell the listeners (write_recipe calls it; a writer
    that puts a library file and its recipe in place by other means calls it too)."""
    for obj in list(_LISTENERS):
        try:
            obj.wrote_library(Path(lib_path))
        except Exception:
            pass
STATE_EXT = ".ecadstate"                # {"source": sha256 of ecadlib's bytes, "built": sha256 of Altium's build}
BUILD, PROJECT, UNIT, REPORT = "ecadlib_build.txt", "ecadlib_build.PrjScr", "ecadlib_build.pas", "ecadlib_build_report.txt"
# The DelphiScript units ecadlib installs into Altium are real .pas files here (package data), not Python strings, so
# they can be opened, diffed and syntax-checked as Pascal. @VERSION@ (in a comment) is the only thing filled in.
SCRIPTS = Path(__file__).with_name("altium_scripts")


def script_text(name):
    """altium_scripts/<name> as Altium reads it: CRLF line ends, @VERSION@ = this ecadlib's version."""
    from . import __version__
    text = (SCRIPTS / name).read_text(encoding="utf-8").replace("\r\n", "\n")   # a CRLF checkout reads the same
    return text.replace("@VERSION@", __version__).replace("\n", "\r\n")
FILL = {"body": "body", "line": "line"}


# ------------------------------------------------------------------ recipe text
def _t(s):
    """A text field: tabs, line breaks and the other control characters would split the record (the readers'
    str.splitlines() also breaks on form feed, \\x1c-\\x1e, \\x85, U+2028/2029), so they become spaces."""
    return re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]+", " ", str(s if s is not None else ""))


def _a(deg):
    return str(int(round(float(deg or 0) * 1000)))


def _s(v):
    """Schematic length (DXP units, 10 mil) -> 1/1000 mil."""
    return str(int(round(float(v) * 10000)))


def _line(*f):
    return "\t".join(_t(x) for x in f)


def step_file(fp, k, body):
    """Where a body's embedded STEP model is written beside its PcbLib (relative, '/' separators): its own folder,
    so the file keeps the model's name and Altium embeds it under that name."""
    name = Path(str((body.get("step") or {}).get("name") or f"{AL.file_stem(fp['name'])}.step").replace("\\", "/")).name
    stem = AL.file_stem(fp["name"])
    if stem != AL.lib_name(fp["name"]):       # 'A/B' and 'A_B' would share a folder (and one STEP file): keep them apart
        stem += "_" + hashlib.sha1(AL.lib_name(fp["name"]).encode("utf-8")).hexdigest()[:6]
    return f"ecadlib_3d/{stem}_{k}/{_t(name)}"


def footprint_lines(fp):
    """Recipe lines for one footprint dict (altium_lib's model: mm, y up)."""
    mm = AL.mm
    out = [_line("FOOTPRINT", AL.lib_name(fp["name"]), AL.clean(fp.get("description", "")), mm(fp.get("height_mm") or 0))]
    for p in fp.get("pads", []):
        w, h = mm(p["w"]), mm(p["h"])
        def exp(v):
            if v is None:
                return "rule", 0
            if v == "none":                 # closed aperture: the expansion altium_lib uses
                return "manual", -max(w, h) // 2 - mm(0.01)
            return "manual", mm(v)          # mm, as altium_lib writes it
        pm, pv = exp(p.get("paste"))
        mm_, mv = exp(p.get("mask"))
        ox, oy = (mm(v) for v in p["offset"]) if p.get("offset") else (0, 0)
        shape = "round" if p["shape"] in ("circle", "oval") else p["shape"]
        out.append(_line("PAD", p["designator"], mm(p["x"]), mm(p["y"]), w, h, _a(p.get("rot")), shape,
                         int(round(p.get("corner", 0))) if p["shape"] == "roundrect" else 0, p.get("layer", AL.TOP),
                         mm(p.get("hole", 0)), p.get("hole_shape", "round"), mm(p.get("slot", 0)), _a(p.get("hole_rot")),
                         1 if p.get("plated", True) else 0, pm, pv, mm_, mv, ox, oy))
    for x1, y1, x2, y2, w, layer in fp.get("tracks", []):
        out.append(_line("TRACK", mm(x1), mm(y1), mm(x2), mm(y2), mm(w), layer))
    for cx, cy, r, a0, a1, w, layer in fp.get("arcs", []):
        out.append(_line("ARC", mm(cx), mm(cy), mm(r), _a(a0), _a(a1), mm(w), layer))
    for x1, y1, x2, y2, layer in fp.get("fills", []):
        out.append(_line("FILL", mm(x1), mm(y1), mm(x2), mm(y2), layer))
    for pts, layer, *ko in fp.get("regions", []):
        out.append(_line("REGION", layer, 1 if ko and ko[0] is not None else 0, len(pts), *[mm(v) for xy in pts for v in xy]))
    for txt, x, y, h, w, rot, layer in fp.get("texts", []):
        out.append(_line("TEXT", txt, mm(x), mm(y), mm(h), mm(w), _a(rot), layer))
    for k, b in enumerate(fp.get("bodies", [])):
        st = b.get("step") or {}
        step = step_file(fp, k, b) if st.get("data") else ""
        rot = st.get("rot") or (0, 0, 0)
        out.append(_line("BODY", fp.get("body_layer", AL.MECH13), mm(b["height"]), mm(b.get("standoff", 0)), step,
                         _a(rot[0]), _a(rot[1]), _a(rot[2]), mm(st.get("dz", 0)), len(b["pts"]),
                         *[mm(v) for xy in b["pts"] for v in xy]))
    return out


def symbol_lines(sym):
    """Recipe lines for one symbol dict (altium_lib's model: DXP units, y up)."""
    parts = sym.get("prim_parts") or [1] * len(sym["prims"])
    modes = sym.get("prim_modes") or [0] * len(sym["prims"])
    out = [_line("SYMBOL", AL.lib_name(sym["name"]), AL.clean(sym.get("description", "")), sym.get("designator", "U?"),
                 sym.get("comment", "*"), sym.get("parts", 1), sym.get("modes", 1))]
    for pr, part, mode in zip(sym["prims"], parts, modes):
        k = pr[0]
        if k == "rect":
            fill = pr[6] if len(pr) > 6 else "body"
            out.append(_line("RECT", part, mode, *map(_s, (min(pr[1], pr[3]), min(pr[2], pr[4]), max(pr[1], pr[3]), max(pr[2], pr[4]))),
                             pr[5] if len(pr) > 5 and pr[5] else 1, FILL.get(fill, "none")))
        elif k == "line":
            out.append(_line("LINE", part, mode, *map(_s, pr[1:5]), pr[5]))
        elif k in ("polyline", "polygon"):
            pts = [_s(v) for xy in pr[1] for v in xy]
            if k == "polyline":
                out.append(_line("POLYLINE", part, mode, pr[2], len(pr[1]), *pts))
            else:
                out.append(_line("POLYGON", part, mode, pr[2], FILL.get(pr[3], "none"), len(pr[1]), *pts))
        elif k == "arc":
            out.append(_line("SARC", part, mode, _s(pr[1]), _s(pr[2]), _s(pr[3]), _a(pr[4]), _a(pr[5]), pr[6]))
        elif k == "circle":
            out.append(_line("CIRCLE", part, mode, _s(pr[1]), _s(pr[2]), _s(pr[3]), pr[4], FILL.get(pr[5], "none")))
        elif k == "text":
            out.append(_line("LABEL", part, mode, _s(pr[1]), _s(pr[2]), pr[4] or 0, AL.clean(pr[3])))
        else:                                   # ("pin", p, side, x, y, length[, show])
            _, p, side, x, y, length, *show = pr
            sn = show[0] if show else True
            sn_name, sn_num = (sn if p.get("show_name") is None else p["show_name"]), (sn if p.get("show_num") is None else p["show_num"])
            out.append(_line("PIN", part, mode, p["num"], AL.overline(p["name"]), AL.ETYPE[p.get("type", "passive")], AL.ORIENT[side],
                             _s(x), _s(y), _s(length), int(bool(sn_name)), int(bool(sn_num)), int(bool(p.get("hidden"))),
                             *AL.pin_symbols(p.get("shape")), AL.clean(p.get("description", "")), AL.clean(p.get("net") or "")))
    (dx, dy), (cx, cy) = sym["label_at"]
    out += [_line("DESIGNATOR", _s(dx), _s(dy)), _line("COMMENT", _s(cx), _s(cy))]
    out += [_line("PARAM", AL.clean(n), AL.clean(v)) for n, v in sym.get("params", [])]
    if sym.get("footprint"):
        out.append(_line("FOOTPRINTLINK", AL.lib_name(sym["footprint"])))
    return out


def recipe_text(kind, filename, items):
    """kind 'PCBLIB' (items: footprint dicts) or 'SCHLIB' (symbol dicts) -> one recipe block (with the header line)."""
    body = []
    for it in items:
        body += footprint_lines(it) if kind == "PCBLIB" else symbol_lines(it)
    return "\n".join(["ECADLIB-BUILD\t1", _line(kind, filename), *body, "END"]) + "\n"


def write_recipe(lib_path, kind, items):
    """Write <lib_path>.ecadbuild next to a library ecadlib just wrote (and any STEP files its bodies embed)."""
    lib_path = Path(lib_path)
    text = recipe_text(kind, lib_path.name, items)
    rp = lib_path.with_name(lib_path.name + EXT)
    if not (rp.is_file() and rp.read_text(encoding="utf-8") == text):
        rp.write_text(text, encoding="utf-8")
    if kind == "PCBLIB":
        for fp in items:
            for k, b in enumerate(fp.get("bodies", [])):
                data = (b.get("step") or {}).get("data")
                if data:
                    sp = lib_path.parent / step_file(fp, k, b)
                    sp.parent.mkdir(parents=True, exist_ok=True)
                    if not (sp.is_file() and sp.read_bytes() == data):
                        sp.write_bytes(data)
    note_written(lib_path)
    return rp


def safe_step(rel):
    """True for a STEP path a recipe may name: ecadlib_3d/... relative to the library's folder, '/' separators, no
    '..', '.', empty or drive parts. A recipe comes with any library someone shares, so a BODY path like
    '../../startup/x.bat' must never be read, copied or handed to Altium."""
    s = str(rel or "")
    if "\\" in s or ":" in s or s.startswith("/"):
        return False
    parts = s.split("/")
    return len(parts) >= 2 and parts[0] == "ecadlib_3d" and all(p not in ("", ".", "..") for p in parts)


def _inside(path, folder):
    try:
        return Path(path).resolve().is_relative_to(Path(folder).resolve())
    except (OSError, ValueError):
        return False


def copy_recipe(src_lib, dst_lib):
    """A library copied elsewhere (dblib-sync copies each part's files into the library folder) takes its recipe along:
    <dst_lib>.ecadbuild and the STEP files its BODY lines name (relative to the library's folder). The recipe's
    library name is the copy's. -> the files written (paths). Nothing when src_lib has no recipe; then a recipe an
    earlier copy left at dst_lib is removed (when src_lib is a library), or Altium would rebuild the new file from it."""
    src_lib, dst_lib = Path(src_lib), Path(dst_lib)
    rp = src_lib.with_name(src_lib.name + EXT)
    if not (rp.is_file() and _inside(rp, src_lib.parent)):    # (a link to any other file is no recipe)
        for ext in (EXT, STATE_EXT):
            stale = dst_lib.with_name(dst_lib.name + ext)
            if src_lib.is_file() and stale.is_file():
                stale.unlink()
        return []
    lines = rp.read_text(encoding="utf-8").splitlines()
    out, written = [], []
    for ln in lines:
        f = ln.split("\t")
        if f[0] in ("PCBLIB", "SCHLIB") and len(f) > 1:
            ln = _line(f[0], dst_lib.name)
        elif f[0] == "BODY" and len(f) > 4 and f[4]:
            src, dst = src_lib.parent / f[4], dst_lib.parent / f[4]
            if not (safe_step(f[4]) and _inside(src, src_lib.parent) and _inside(dst, dst_lib.parent)):
                f[4] = ""                       # not a STEP file beside the library: the body keeps no model
                out.append("\t".join(f))
                continue
            if src.is_file() and not (dst.is_file() and dst.read_bytes() == src.read_bytes()):
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
                written.append(dst)
        out.append(ln)
    text = "\n".join(out) + "\n"
    dst = dst_lib.with_name(dst_lib.name + EXT)
    if not (dst.is_file() and dst.read_text(encoding="utf-8") == text):
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
        written.append(dst)
    if src_lib.is_file():
        record(dst_lib, _sha(src_lib.read_bytes()))
    return written


# ------------------------------------------------------------------ edits made in Altium (<file>.ecadstate)
def _sha(data):
    return hashlib.sha256(data).hexdigest()


def state_of(lib):
    """The library's .ecadstate ({"source", "built"}), or None (none, or not readable)."""
    lib = Path(lib)
    try:
        st = json.loads(lib.with_name(lib.name + STATE_EXT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) and st.get("source") else None


def synced_sha(lib):
    """The sha256 of the bytes dblib-sync wrote as this library, from the ecadlib_sync.json of its library folder; None:
    not recorded. It says whose bytes a library is when its .ecadstate is gone (a folder kept in git or copied by hand)."""
    lib = Path(lib)
    try:
        st = json.loads((lib.parent.parent / "ecadlib_sync.json").read_text(encoding="utf-8"))
        return st["writers"]["files"][f"{lib.parent.name}/{lib.name}"]["sha256"] or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def mark_edited(lib):
    """No record says what this library is, and it is not ecadlib's file: from now on it counts as changed in Altium."""
    _save_state(lib, {"source": "unknown", "built": "unknown"})


def _save_state(lib, st):
    lib = Path(lib)
    p, text = lib.with_name(lib.name + STATE_EXT), json.dumps(st, sort_keys=True) + "\n"
    if not (p.is_file() and p.read_text(encoding="utf-8") == text):
        p.write_text(text, encoding="utf-8")


def record(lib, source):
    """ecadlib's bytes for lib (sha256 `source`) are, or are about to be, on disk. An earlier build is only kept when
    it was built from these same bytes."""
    old = state_of(lib) or {}
    _save_state(lib, {"source": source, "built": old.get("built") if old.get("source") == source else None})


def is_build(lib, rp=None):
    """Is the library what Altium builds from its recipe (rp; None: the one beside it)?"""
    lib = Path(lib)
    rp = Path(rp) if rp else lib.with_name(lib.name + EXT)
    try:
        return rp.is_file() and not compare_one(lib, rp)
    except (ValueError, OSError, KeyError, IndexError):
        return False


def lib_state(lib, rp=None, save=True):
    """'new' (ecadlib's bytes, not built yet), 'built' (as Altium built it), 'edited' (changed after that) or
    'unknown' (no .ecadstate: written before ecadlib kept one). Without one, the bytes dblib-sync recorded are the ones
    ecadlib wrote. rp: its recipe, to recognise Altium's first build."""
    lib = Path(lib)
    st = state_of(lib)
    if not lib.is_file():
        return "unknown"
    h = _sha(lib.read_bytes())
    if st is None:
        st = {"source": synced_sha(lib)}
        if st["source"] in (None, h):
            return "unknown"
    if h == st["source"]:
        return "new"
    if h == st.get("built"):
        return "built"
    if not st.get("built") and is_build(lib, rp):   # the first file after ecadlib's that still matches the recipe:
        if save:                                    # what Altium built. Remember it, so a later edit shows.
            _save_state(lib, dict(st, built=h))
        return "built"
    return "edited"


def replace_action(src_data, dst, overwrite_edits=False, save=True):
    """May a copy of ecadlib's library (bytes src_data) go over dst? -> 'copy', 'keep' (dst is Altium's build of these
    same bytes: nothing to do) or 'edited' (someone changed dst in Altium: leave it, unless overwrite_edits)."""
    dst = Path(dst)
    if not dst.is_file():
        return "copy"
    s = lib_state(dst, save=save)
    if s == "edited" and not overwrite_edits:
        return "edited"
    if s == "built" and (state_of(dst) or {"source": synced_sha(dst)})["source"] == _sha(src_data):
        return "keep"
    return "copy"


def keep_copy(lib, today=None):
    """A dated copy of a library beside it (<file>.<date>.bak, which neither Altium nor ecadlib reads) -> its path."""
    from .fsutil import dated_copy
    return dated_copy(lib, lambda day, n: f"{Path(lib).name}.{day}{f'-{n}' if n > 1 else ''}.bak", today)


EDITED_NOTE = ("changed in Altium since ecadlib last built it: left as it is (dblib-sync --overwrite-edits, "
               "altium-native write --rebuild-all replace it)")


# ------------------------------------------------------------------ collecting a library folder
def recipe_steps(lib_path):
    """The STEP files the recipe next to a library names (ecadlib_3d/<footprint>_<n>/<model>, relative to the library's
    folder, '/' separators); [] when it has no recipe."""
    rp = Path(lib_path).with_name(Path(lib_path).name + EXT)
    if not rp.is_file():
        return []
    return [f[4] for f in (ln.split("\t") for ln in rp.read_text(encoding="utf-8").splitlines())
            if f[0] == "BODY" and len(f) > 4 and f[4] and safe_step(f[4])]


def recipes(folder):
    """[(library path relative to folder, recipe path)] for every recipe under folder whose library exists."""
    folder = Path(folder)
    out = []
    for rp in sorted(folder.rglob("*" + EXT)):
        lib = rp.with_name(rp.name[:-len(EXT)])
        if lib.is_file():
            out.append((lib.relative_to(folder), rp))
    return out


def to_build(folder, rebuild_all=False, leave=()):
    """-> (recipes to build, {"built": [rel], "edited": [rel]}): what Altium still has to build, and what it leaves
    alone (already built from ecadlib's current bytes, or changed in Altium since). leave: library files that are no
    part of it (held parts', held_out)."""
    folder = Path(folder)
    build, left = [], {"built": [], "edited": []}
    leave = {Path(p).resolve() for p in leave}
    for rel, rp in recipes(folder):
        if (folder / rel).resolve() in leave:
            continue
        s = "new" if rebuild_all else lib_state(folder / rel, rp)
        if s in ("built", "edited"):
            left[s].append(rel.as_posix())
        else:
            build.append((rel, rp))
    return build, left


def build_text(folder, found=None):
    """ecadlib_build.txt for a folder: each recipe with its library path (Windows separators, relative to the folder).
    found: the recipes to take (default: every one, recipes(folder))."""
    lines = ["ECADLIB-BUILD\t1"]
    for rel, rp in (recipes(folder) if found is None else found):
        for ln in rp.read_text(encoding="utf-8").splitlines():
            if ln.startswith("ECADLIB-BUILD"):
                continue
            kind = ln.split("\t", 1)[0]
            if kind in ("PCBLIB", "SCHLIB"):
                ln = _line(kind, str(rel).replace("/", "\\"))
            elif kind == "BODY":           # STEP files sit beside their PcbLib: make the name folder-relative
                f = ln.split("\t")
                if len(f) > 4 and f[4]:         # only ecadlib_3d/... beside the library (safe_step), else no model
                    f[4] = str(rel.parent / f[4]).replace("/", "\\") if safe_step(f[4]) else ""
                ln = "\t".join(f)
            lines.append(ln)
    return "\n".join(lines) + "\n"


def write(folder, out=None, rebuild_all=False, leave=()):
    """Write ecadlib_build.txt and the script project into out (default: folder). -> report dict. Libraries Altium
    already built from ecadlib's current bytes, and libraries changed in Altium since, are left out (to_build);
    rebuild_all takes every one. leave: library files to leave out whatever their state."""
    folder = Path(folder)
    out = Path(out) if out else folder
    out.mkdir(parents=True, exist_ok=True)
    found, left = to_build(folder, rebuild_all, leave)
    text = build_text(folder, found)
    if out.resolve() != folder.resolve():       # the script resolves library paths from its own folder
        import os
        prefix = Path(os.path.relpath(folder, out))
        fixed = []
        for ln in text.splitlines():
            f = ln.split("\t")
            if f[0] in ("PCBLIB", "SCHLIB") or (f[0] == "BODY" and f[4]):
                i = 1 if f[0] != "BODY" else 4
                f[i] = str(prefix / f[i].replace("\\", "/")).replace("/", "\\")
            fixed.append("\t".join(f))
        text = "\n".join(fixed) + "\n"
    written = []
    for name, data in ((BUILD, text.encode("utf-8-sig")),   # BOM: TStringList.LoadFromFile reads it as UTF-8
                       (PROJECT, prjscr_text().encode("utf-8")), (UNIT, pas_text().encode("utf-8"))):
        if not ((out / name).is_file() and (out / name).read_bytes() == data):   # unchanged files keep their date
            (out / name).write_bytes(data)
            written.append(name)
    return {"folder": str(folder), "out": str(out), "libraries": [r.as_posix() for r, _ in found],
            "up_to_date": left["built"], "edited": left["edited"], "files": [BUILD, PROJECT, UNIT], "written": written}


def prjscr_text():
    return "\r\n".join(["[Design]", "Version=1.0", "", "[Document1]", f"DocumentPath={UNIT}", ""])


# ------------------------------------------------------------------ the DelphiScript
# Every identifier the script calls from Altium, and where it is documented (TRxxxx = Altium scripting reference PDFs
# as kept in github.com/Altium-Designer-addons/scripting-reference; "examples" = Altium's own PCB / SCH example scripts
# shipped with Altium Designer: CreateComponentInLibrary.pas (PCB), CreateSchObjects / LibraryIterator scripts (SCH)).
ALTIUM_API = {
    "Client": "TR0135 System Reference (Client object)",
    "OpenNewDocument": "TR0135 IClient.OpenNewDocument(Kind, FileName, NickName, ReadOnly) : IServerDocument",
    "ShowDocument": "TR0135 IClient.ShowDocument(Document)",
    "CloseDocument": "TR0135 IClient.CloseDocument(Document)",
    "GetDocumentByPath": "TR0135 IClient.GetDocumentByPath(Path) : IServerDocument",
    "DoFileSave": "TR0135 IServerDocument.DoFileSave(Kind)",
    "SetModified": "TR0135 IServerDocument.SetModified",
    "PCBServer": "PCB API reference: global PCBServer : IPCB_ServerInterface",
    "GetCurrentPCBLibrary": "PCB API: IPCB_ServerInterface.GetCurrentPCBLibrary : IPCB_Library",
    "CreatePCBLibComp": "PCB API: IPCB_ServerInterface.CreatePCBLibComp (example CreateComponentInLibrary)",
    "RegisterComponent": "PCB API: IPCB_Library.RegisterComponent",
    "RemoveComponent": "PCB API: IPCB_Library.RemoveComponent",
    "CurrentComponent": "PCB API: IPCB_Library.CurrentComponent",
    "PCBObjectFactory": "PCB API: IPCB_ServerInterface.PCBObjectFactory(ObjectId, DimensionKind, CreationMode)",
    "PCBContourFactory": "PCB API: IPCB_ServerInterface.PCBContourFactory : IPCB_Contour",
    "AddPoint": "PCB API: IPCB_Contour.AddPoint(X, Y)",
    "SetOutlineContour": "PCB API: IPCB_Region / IPCB_ComponentBody.SetOutlineContour",
    "AddPCBObject": "PCB API: IPCB_LibComponent.AddPCBObject (example CreateComponentInLibrary)",
    "PreProcess": "PCB API: IPCB_ServerInterface.PreProcess", "PostProcess": "PCB API: IPCB_ServerInterface.PostProcess",
    "SendMessageToRobots": "PCB API: IPCB_ServerInterface.SendMessageToRobots (example CreateComponentInLibrary)",
    "I_ObjectAddress": "PCB / SCH API: object address for robot messages",
    "GetState_Cache": "PCB API: IPCB_Pad.GetState_Cache : TPadCache (AD26 SDK IPCB_Pad.Internal_GetState_Cache)",
    "SetState_Cache": "PCB API: IPCB_Pad.SetState_Cache(TPadCache) (AD26 SDK; ScriptingSystem wraps TPadCache with setters)",
    "SetState_StackCRPctOnLayer": "PCB API: IPCB_Pad.SetState_StackCRPctOnLayer(Layer, Percent) (rounded-rectangle corner)",
    "SetState_XPadOffset": "PCB API: IPCB_Pad.SetState_XPadOffset(Layer, Offset) (XPadOffset[Layer]: copper from the hole)",
    "SetState_YPadOffset": "PCB API: IPCB_Pad.SetState_YPadOffset(Layer, Offset) (YPadOffset[Layer]: copper from the hole)",
    "ModelFactory_CreateExtruded": "PCB API: IPCB_ComponentBody.ModelFactory_CreateExtruded(Standoff, Height, Colour)",
    "ModelFactory_FromFilename": "PCB API: IPCB_ComponentBody.ModelFactory_FromFilename(FileName, Embedded)",
    "SetState_FromModel": "PCB API: IPCB_ComponentBody.SetState_FromModel",
    "SetState": "PCB API: IPCB_Model.SetState(RotX, RotY, RotZ, Dz)",
    "MechanicalLayer": "PCB API: LayerUtils.MechanicalLayer(N) (AD19+ layer ids)",
    "LayerUtils": "PCB API: LayerUtils",
    "SchServer": "Schematic API reference: global SchServer : ISch_ServerInterface",
    "GetCurrentSchDocument": "SCH API: ISch_ServerInterface.GetCurrentSchDocument (an ISch_Lib in the library editor)",
    "SchObjectFactory": "SCH API: ISch_ServerInterface.SchObjectFactory(ObjectId, CreationMode)",
    "AddSchComponent": "SCH API: ISch_Lib.AddSchComponent", "RemoveSchComponent": "SCH API: ISch_Lib.RemoveSchComponent",
    "CurrentSchComponent": "SCH API: ISch_Lib.CurrentSchComponent",
    "AddSchObject": "SCH API: ISch_BasicContainer.AddSchObject",
    "AddSchImplementation": "SCH API: ISch_Component.AddSchImplementation : ISch_Implementation",
    "AddDataFileLink": "SCH API: ISch_Implementation.AddDataFileLink(EntityName, Location, FileKind)",
    "ClearAllDatafileLinks": "SCH API: ISch_Implementation.ClearAllDatafileLinks",
    "RobotManager": "SCH API: ISch_ServerInterface.RobotManager", "SendMessage": "SCH API: ISch_RobotManager.SendMessage",
    "GraphicallyInvalidate": "SCH API: ISch_Document.GraphicallyInvalidate",
    "Point": "SCH API: Point(X, Y) : TLocation", "MilsToCoord": "TR0135 / SCH API: MilsToCoord",
    "GetRunningScriptProjectName": "used in Altium-Designer-addons scripts; ecadlib altium-pkg's install script",
    "ExtractFilePath": "TR0136 p29", "FileExists": "TR0135 p143", "DeleteFile": "TR0120 File IO Routines",
    "RenameFile": "TR0120 File IO Routines", "FileOpen": "TR0120 File IO Routines", "FileSeek": "TR0120 File IO Routines",
    "FileClose": "TR0120 File IO Routines",
    "TStringList": "TR0135 Helper classes; TR0120 p10", "LoadFromFile": "TStringList.LoadFromFile",
    "SaveToFile": "TR0135 p196 (TStringList)", "Add": "TStringList.Add", "Clear": "TStringList.Clear",
    "Count": "TStringList.Count", "Strings": "TStringList.Strings", "Create": "constructors", "Free": "destructor, TR0120 p10",
    "StrToInt": "TR0120 String Routines", "IntToStr": "TR0120 p6", "Copy": "TR0120 p17", "Length": "TR0120 p17",
    "Pos": "TR0120 p17", "Trim": "TR0120 p17", "ShowMessage": "TR0120 p3", "Inc": "TR0120 Ordinal Routines",
}

# Object properties and enum constants the script sets, from the same references: IPCB_Pad / IPCB_Track / IPCB_Arc /
# IPCB_Fill / IPCB_Region / IPCB_Text / IPCB_ComponentBody / IPCB_LibComponent (PCB API reference, "PCB Objects
# Interfaces"; TLayer, TShape, TObjectId, TPadMode, TMaskExpansionMode, THoleType enums) and ISch_Component /
# ISch_Pin / ISch_Rectangle / ISch_Line / ISch_Polyline / ISch_Arc / ISch_Ellipse / ISch_Label / ISch_Parameter /
# ISch_Implementation (Schematic API reference; TObjectId, TPinElectrical, TRotationBy90 enums).
PROPERTIES = {
    "pcb": ["X", "Y", "Name", "Mode", "TopXSize", "TopYSize", "MidXSize", "MidYSize", "BotXSize", "BotYSize", "TopShape",
            "MidShape", "BotShape", "Rotation", "Layer", "HoleSize", "HoleType", "HoleWidth", "HoleRotation", "Plated",
            "PasteMaskExpansion", "PasteMaskExpansionValid", "SolderMaskExpansion", "SolderMaskExpansionValid", "X1", "Y1",
            "X2", "Y2", "Width", "XCenter", "YCenter", "Radius", "StartAngle", "EndAngle", "LineWidth", "X1Location",
            "Y1Location", "X2Location", "Y2Location", "IsKeepout", "UseTTFonts", "Text", "XLocation", "YLocation", "Size",
            "BodyProjection", "Model", "Description", "Height",
            "ePadObject", "eTrackObject", "eArcObject", "eFillObject", "eRegionObject", "eTextObject",
            "eComponentBodyObject", "eNoDimension", "eCreate_Default", "ePadMode_Simple", "eRectangular", "eRounded",
            "eRoundedRectangular", "eOctagonal", "eRoundHole", "eSquareHole", "eSlotHole", "eCacheManual", "eCacheValid",
            "eTopLayer", "eMidLayer1", "eBottomLayer", "eTopOverlay", "eBottomOverlay", "eTopPaste", "eBottomPaste",
            "eTopSolder", "eBottomSolder", "eKeepOutLayer", "eMultiLayer", "eBoardSide_Top", "c_Broadcast",
            "PCBM_BoardRegisteration"],
    "sch": ["Designator", "Electrical", "Orientation", "Location", "PinLength", "ShowName", "ShowDesignator", "IsHidden",
            "Symbol_InnerEdge", "Symbol_OuterEdge", "Symbol_Inner", "Symbol_Outer", "HiddenNetName", "Corner", "Color",
            "AreaColor", "IsSolid", "VerticesCount", "Vertex", "SecondaryRadius", "OwnerPartId", "OwnerPartDisplayMode",
            "CurrentPartID", "DisplayMode", "DisplayModeCount", "PartCount", "LibReference", "ComponentDescription",
            "Comment", "ModelName", "ModelType", "IsCurrent",
            "eSchComponent", "ePin", "eRectangle", "eLine", "ePolyline", "ePolygon", "eArc", "eEllipse", "eLabel",
            "eParameter", "c_BroadCast", "SCHM_PrimitiveRegistration"],
}


def pas_text():
    """The DelphiScript unit (CRLF)."""
    return PAS.replace("\r\n", "\n").replace("\n", "\r\n")


PAS = (SCRIPTS / UNIT).read_text(encoding="utf-8").replace("\r\n", "\n")   # the unit itself: altium_scripts/ecadlib_build.pas


# ------------------------------------------------------------------ compare what Altium saved with the recipes
def _recipe_items(rp):
    """{name: {"pads"|"pins": [fields...]}} from one recipe file."""
    out, cur = {}, None
    for ln in Path(rp).read_text(encoding="utf-8").splitlines():
        f = ln.split("\t")
        if f[0] in ("FOOTPRINT", "SYMBOL"):
            cur = out.setdefault(f[1], {"pads": [], "pins": [], "params": {}, "footprint": None})
            if f[0] == "SYMBOL":
                cur["parts"] = int(f[5])
        elif f[0] == "PARAM" and cur is not None:
            cur["params"][f[1]] = f[2]
        elif f[0] == "FOOTPRINTLINK" and cur is not None:
            cur["footprint"] = f[1]
        elif f[0] == "PAD" and cur is not None:
            pad = {"designator": f[1], "x": int(f[2]), "y": int(f[3]), "w": int(f[4]), "h": int(f[5]), "hole": int(f[10])}
            if len(f) > 18:                     # rotation, layer, plating, paste / mask: an edit there is an edit too
                pad.update(rot=int(f[6]) / 1000, layer=int(f[9]), plated=f[14] == "1",
                           paste=(f[15] == "manual", int(f[16])), mask=(f[17] == "manual", int(f[18])))
            if len(f) > 20:                     # copper offset from the hole (x, y), pad frame
                pad["offset"] = (int(f[19]), int(f[20]))
            if len(f) > 13:                     # shape, corner radius, hole shape / slot: Altium must build those too
                pad.update(shape=f[7], corner=int(f[8]), hole_shape=f[11], slot=int(f[12]), hole_rot=int(f[13]) / 1000)
            cur["pads"].append(pad)
        elif f[0] == "PIN" and cur is not None:
            pin = {"num": f[3], "name": f[4], "x": round(int(f[7]) / 10000), "y": round(int(f[8]) / 10000),
                   "length": round(int(f[9]) / 10000), "orient": int(f[6]), "etype": int(f[5])}
            if len(f) > 16:                     # the part and display mode it is in, hidden, IEEE symbols (dot, clock)
                pin.update(part=int(f[1]), mode=int(f[2]), hidden=f[12] == "1", symbols=tuple(int(v) for v in f[13:17]))
            cur["pins"].append(pin)
        elif f[0] in PRIM_KINDS and cur is not None:
            cur.setdefault("prims", []).append(f)
    return out


PRIM_KINDS = {"TRACK", "ARC", "FILL", "REGION", "TEXT", "BODY",          # PCB primitives beyond pads
              "RECT", "LINE", "POLYLINE", "POLYGON", "SARC", "CIRCLE", "LABEL"}       # symbol graphics
SCH_RECORD = {"RECT": "14", "LINE": "13", "POLYLINE": "6", "POLYGON": "7", "SARC": "12", "CIRCLE": "8", "LABEL": "4"}
SCH_NAME = {v: k.lower() for k, v in SCH_RECORD.items()}


def _mil_units(v):
    """'12.5mil' (a body's parameter) -> internal units; None when absent or not a length."""
    try:
        return round(float(str(v).lower().removesuffix("mil")) * 10000)
    except ValueError:
        return None


def _model_file(name):
    """A STEP model's file name, without folders."""
    return str(name or "").replace("\\", "/").rsplit("/", 1)[-1]


def _ring_same(a, b, tol):
    """Two closed outlines with the same corners, whatever the first corner or the direction (a repeated closing
    corner is dropped)."""
    norm = lambda pts: pts[:-1] if len(pts) > 1 and all(abs(u - v) <= tol for u, v in zip(pts[0], pts[-1])) else pts
    a, b = norm(list(a)), norm(list(b))
    if len(a) != len(b):
        return False
    if not a:
        return True
    near = lambda p, q: abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol
    for seq in (b, b[::-1]):
        for k in range(len(seq)):
            if near(a[0], seq[k]) and all(near(a[i], seq[(k + i) % len(seq)]) for i in range(len(a))):
                return True
    return False


def _pcb_prims(recipe_lines):
    """Recipe TRACK / ARC / FILL / REGION / TEXT / BODY lines -> [(kind, layer, value)] to match against the file's."""
    out = []
    for f in recipe_lines:
        k, n = f[0], lambda i: int(f[i])
        if k == "TRACK":
            out.append(("track", n(6), ((n(1), n(2)), (n(3), n(4)), n(5))))
        elif k == "ARC":
            out.append(("arc", n(7), (n(1), n(2), n(3), int(f[4]) / 1000, int(f[5]) / 1000, n(6))))
        elif k == "FILL":
            out.append(("fill", n(5), (min(n(1), n(3)), min(n(2), n(4)), max(n(1), n(3)), max(n(2), n(4)))))
        elif k == "REGION":
            out.append(("region", n(1), (f[2] == "1", [(n(4 + 2 * i), n(5 + 2 * i)) for i in range(n(3))])))
        elif k == "TEXT":
            out.append(("text", n(7), (f[1], n(2), n(3), n(4), n(5), int(f[6]) / 1000)))
        elif k == "BODY":
            place = (int(f[5]) / 1000, int(f[6]) / 1000, int(f[7]) / 1000, n(8))     # rx ry rz (deg), dz
            out.append(("body", n(1), (_model_file(f[4]), n(2), n(3), [(n(10 + 2 * i), n(11 + 2 * i)) for i in range(n(9))],
                                       place)))
    return out


def _model_place(pr):
    """A body record's 3D model rotation and lift -> (rx, ry, rz in degrees, dz in internal units); absent = 0."""
    def num(k, f):
        v = f(pr.get(k)) if pr.get(k) not in (None, "") else 0
        try:
            return float(v) if v is not None else 0.0
        except ValueError:
            return 0.0
    return (num("MODEL.3D.ROTX", float), num("MODEL.3D.ROTY", float), num("MODEL.3D.ROTZ", float),
            num("MODEL.3D.DZ", _mil_units))


def _file_prims(records):
    """The file's PCB records other than pads -> [(kind, layer, value)] in _pcb_prims' form (a via, or a record kind
    the recipe has no line for, as (kind, layer, None): never in the recipe)."""
    out = []
    for r in records:
        t = r["type"]
        if t == "pad":
            continue
        if t == "track":
            out.append(("track", r["layer"], ((r["x1"], r["y1"]), (r["x2"], r["y2"]), r["w"])))
        elif t == "arc":
            out.append(("arc", r["layer"], (r["cx"], r["cy"], r["r"], r["a0"], r["a1"], r["w"])))
        elif t == "fill":
            out.append(("fill", r["layer"], (min(r["x1"], r["x2"]), min(r["y1"], r["y2"]), max(r["x1"], r["x2"]), max(r["y1"], r["y2"]))))
        elif t == "region":
            flags = struct.unpack_from("<H", r["raw"][0], 1)[0] if len(r["raw"][0]) >= 3 else 0
            ko = "KEEPOUTRESTRICTIONS=" in r.get("params", "").upper() or bool(flags & 0x200)
            out.append(("region", r["layer"], (ko, [(round(x), round(y)) for x, y in r["pts"]])))
        elif t == "text":
            out.append(("text", r["layer"], (r["text"], r["x"], r["y"], r["h"], r["w"], r["rot"])))
        elif t == "body":
            pr = AL.parse_params(r.get("params", ""))
            model = _model_file(pr.get("MODEL.NAME")) if pr.get("MODEL.EMBED", "").upper() == "TRUE" else ""
            out.append(("body", r["layer"], (model, _mil_units(pr.get("OVERALLHEIGHT")), _mil_units(pr.get("STANDOFFHEIGHT")),
                                             [(round(x), round(y)) for x, y in r["pts"]], _model_place(pr))))
        else:
            out.append((t, r["layer"], None))
    return out


def _angle_same(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d) <= 0.01


def _prim_same(kind, a, b, tol):
    """A recipe primitive a and one of the file's, b (same kind and layer), are the same as far as Altium keeps it:
    track ends in either order, an arc's angles modulo 360, a region's / body's outline from any corner and in either
    direction. Text box sizes are Altium's own and not compared; a STEP body's height comes from its model (the
    rebuild's SetState_FromModel), its rotation and lift from the recipe."""
    close = lambda u, v: abs(u - v) <= tol
    if b is None:
        return False
    if kind == "track":
        (p1, p2, w), (q1, q2, v) = a, b
        ends = lambda p, q: close(p[0], q[0]) and close(p[1], q[1])
        return close(w, v) and ((ends(p1, q1) and ends(p2, q2)) or (ends(p1, q2) and ends(p2, q1)))
    if kind == "arc":
        full = lambda s, e: abs(abs(e - s) - 360) <= 0.01 or abs(e - s) <= 0.01
        angles = (full(a[3], a[4]) and full(b[3], b[4])) or (_angle_same(a[3], b[3]) and _angle_same(a[4], b[4]))
        return all(close(u, v) for u, v in zip(a[:3] + a[5:], b[:3] + b[5:])) and angles
    if kind == "fill":
        return all(close(u, v) for u, v in zip(a, b))
    if kind == "region":
        return a[0] == b[0] and _ring_same(a[1], b[1], tol)
    if kind == "text":
        return a[0] == b[0] and all(close(u, v) for u, v in zip(a[1:5], b[1:5])) and _angle_same(a[5], b[5])
    if kind == "body":
        if a[0].lower() != b[0].lower():
            return False
        if not a[0] and not (b[1] is not None and close(a[1], b[1]) and b[2] is not None and close(a[2], b[2])):
            return False                             # an extruded body: its heights are the recipe's
        if a[0] and len(a) > 4 and len(b) > 4:       # a STEP model: turned and lifted as the recipe says (Altium's
            pa, pb = a[4], b[4]                      # rebuild applies them: M.SetState(rx, ry, rz, dz), R-G2-5)
            if not (all(_angle_same(u, v) for u, v in zip(pa[:3], pb[:3])) and close(pa[3], pb[3])):
                return False
        return _ring_same(a[3], b[3], tol)
    return False


def _prim_diffs(name, want, got, tol):
    """Recipe primitives Altium's file lacks (or has changed) and file primitives the recipe has none of, counted per
    kind and layer."""
    left = list(got)
    missing = []
    for kind, layer, a in want:
        k = next((i for i, (gk, gl, b) in enumerate(left) if gk == kind and gl == layer and _prim_same(kind, a, b, tol)), None)
        if k is None:
            missing.append((kind, layer))
        else:
            left.pop(k)
    out = []
    for what, xs in (("of the recipe missing or different", missing), ("not in the recipe", [x[:2] for x in left])):
        counts = {}
        for x in xs:
            counts[x] = counts.get(x, 0) + 1
        for (kind, layer), n in sorted(counts.items()):
            out.append(f"{name}: {n} {kind}{'s' if n > 1 else ''} on layer {layer} {what}")
    return out


def _key(d):
    """Sort key of a pad (designator) or pin (num, then part and display mode: a KiCad unit-0 pin is in every part,
    at the same spot); an unnumbered pad (NPTH mounting hole) has designator ''."""
    if "designator" in d:
        return (str(d["designator"] or ""), 0, 0, d["x"], d["y"])
    return (str(d.get("num") or ""), int(d.get("part") or 0), int(d.get("mode") or 0), d["x"], d["y"])


def _pad_diffs(a, b, tol):
    """The fields beyond x/y/w/h/hole where Altium's pad b differs from the recipe's pad a (old recipes: none)."""
    bad = []
    if "rot" not in a:
        return bad
    d = abs(a["rot"] - float(b.get("rot") or 0)) % 360
    if min(d, 360 - d) > 0.01:
        bad.append(f"rot {float(b.get('rot') or 0):g} != {a['rot']:g}")
    if b.get("layer") is not None and b["layer"] != a["layer"]:
        bad.append(f"layer {b['layer']} != {a['layer']}")
    if a["hole"] and bool(b.get("plated", True)) != a["plated"]:
        bad.append(f"plated {bool(b.get('plated'))} != {a['plated']}")
    got = tuple(b.get("offset") or (0, 0))
    if "offset" in a and any(abs(u - v) > tol for u, v in zip(a["offset"], got)):
        bad.append(f"offset {got} != {a['offset']}")
    if "shape" in a and b.get("shape") is not None and AL.SHAPE.get(a["shape"]) != b["shape"]:
        bad.append(f"shape {b['shape']} != {AL.SHAPE.get(a['shape'])} ({a['shape']})")
    elif a.get("shape") == "roundrect" and b.get("corner") is not None and abs(b["corner"] - a["corner"]) > 1:
        bad.append(f"corner {b['corner']}% != {a['corner']}%")
    if a["hole"] and "hole_shape" in a:
        hs = AL.HOLE.get(a["hole_shape"], 0)
        if b.get("hole_shape", 0) != hs:
            bad.append(f"hole shape {b.get('hole_shape', 0)} != {hs} ({a['hole_shape']})")
        elif hs == AL.HOLE["slot"]:
            d = abs(a["hole_rot"] - float(b.get("hole_rot") or 0)) % 180
            if abs(a["slot"] - (b.get("slot") or 0)) > tol or min(d, 180 - d) > 0.01:
                bad.append(f"slot {b.get('slot')} at {float(b.get('hole_rot') or 0):g} != {a['slot']} at {a['hole_rot']:g}")
    for k in ("paste", "mask"):
        manual, v = a[k]
        mode = b.get(f"{k}_mode")
        if mode is None:
            continue
        if (mode == 2) != manual:
            bad.append(f"{k} {'manual' if mode == 2 else 'rule'} != {'manual' if manual else 'rule'}")
        elif manual and b.get(k) is not None and abs(b[k] - v) > tol:
            bad.append(f"{k} {b[k]} != {v}")
    return bad


def best_fit_name(want, got):
    """True when got is want as a cp1252 pin record holds it: every character cp1252 can store is the same, and each
    one it can't ('Φ', 'ϕ') became one character - '?' as ecadlib writes it, or Windows' best-fit substitute ('F')
    that Altium writes when it rebuilds the library. The SchLib pin record has no UTF-8 copy of the name."""
    if not AL.not_cp1252(want) or len(want) != len(got):
        return False
    return all(a == b or (AL.not_cp1252(a) and not AL.not_cp1252(b)) for a, b in zip(want, got))


def compare_one(lib, rp, tol=10, known=None):
    """-> list of problems ('' list = match) between an Altium-saved library and its recipe. tol: internal units.
    known: a list that gets the expected differences (pin names cp1252 can't hold, see best_fit_name) instead."""
    known = [] if known is None else known
    want = _recipe_items(rp)
    probs = []
    if lib.suffix.lower() == ".pcblib":
        comps = {c["name"]: c["records"] for c in AL.read_pcblib(lib)}
        got = {n: [r for r in rs if r["type"] == "pad"] for n, rs in comps.items()}
        for name, w in want.items():
            if name not in got:
                probs.append(f"{lib.name}: footprint {name} missing")
                continue
            # every other primitive too, per kind and layer: a custom pad's copper region, paste windows, outlines,
            # text, 3D bodies (with pads alone, an Altium build without them passed as 'built')
            probs += _prim_diffs(f"{lib.name}/{name}", _pcb_prims(w.get("prims", [])), _file_prims(comps[name]), tol)
            g = got[name]
            if len(g) != len(w["pads"]):
                probs.append(f"{lib.name}/{name}: {len(g)} pads, recipe has {len(w['pads'])}")
            for a, b in zip(sorted(w["pads"], key=_key), sorted(g, key=_key)):
                bad = [f"{k} {b[k]} != {a[k]}" for k in ("x", "y", "w", "h", "hole") if abs(a[k] - b[k]) > tol]
                bad += _pad_diffs(a, b, tol)
                if a["designator"] != b["designator"] or bad:
                    probs.append(f"{lib.name}/{name} pad {a['designator']}: " + ", ".join(bad)
                                 + ("" if a["designator"] == b["designator"] else f" (got {b['designator']})"))
    else:
        _, comps = AL.read_schlib(lib)
        recs = {c["name"]: c["records"] for c in comps}
        got = {n: [r for r in rs if r.get("RECORD") == "2"] for n, rs in recs.items()}
        for name, w in want.items():
            if name not in got:
                probs.append(f"{lib.name}: symbol {name} missing")
                continue
            g = got[name]
            head = next((r for r in recs[name] if r.get("RECORD") == "1"), {})
            if str(head.get("PARTCOUNT")) != str(w["parts"] + 1):      # Altium saves parts + 1
                probs.append(f"{lib.name}/{name}: PARTCOUNT {head.get('PARTCOUNT')} != {w['parts'] + 1}")
            params = {r.get("NAME"): r.get("TEXT", "") for r in recs[name] if r.get("RECORD") == "41"}
            for k, v in w["params"].items():
                if params.get(k) != v:
                    probs.append(f"{lib.name}/{name}: parameter {k} {params.get(k)!r} != {v!r}")
            models = [r.get("MODELNAME") for r in recs[name] if r.get("RECORD") == "45"]
            if w["footprint"] and w["footprint"] not in models:
                probs.append(f"{lib.name}/{name}: footprint link {w['footprint']} missing (got {models})")
            if len(g) != len(w["pins"]):
                probs.append(f"{lib.name}/{name}: {len(g)} pins, recipe has {len(w['pins'])}")
            gw, gg = {}, {}                  # symbol graphics: how many of each kind in each part and display mode
            for f in w.get("prims", []):
                if f[0] in SCH_RECORD:
                    k = (f[0].lower(), int(f[1]), int(f[2]))
                    gw[k] = gw.get(k, 0) + 1
            for r in recs[name]:
                if r.get("RECORD") in SCH_NAME:
                    try:
                        k = (SCH_NAME[r["RECORD"]], int(r.get("OWNERPARTID", 0)), int(r.get("OWNERPARTDISPLAYMODE", 0)))
                    except ValueError:
                        k = (SCH_NAME[r["RECORD"]], -2, -2)
                    gg[k] = gg.get(k, 0) + 1
            for k in sorted(set(gw) | set(gg)):
                if gw.get(k, 0) != gg.get(k, 0):
                    probs.append(f"{lib.name}/{name}: {gg.get(k, 0)} {k[0]} in part {k[1]} mode {k[2]}, recipe has {gw.get(k, 0)}")
            for a, b in zip(sorted(w["pins"], key=_key), sorted(g, key=_key)):
                bad = [k for k in ("x", "y", "length", "orient", "etype") if a[k] != b[k]]
                if "part" in a:
                    b = dict(b, hidden=bool(b["conglomerate"] & 0x04), symbols=tuple(b["symbols"]))
                    bad += [k for k in ("part", "mode", "hidden", "symbols") if a[k] != b[k]]
                if a["name"] != b["name"] and best_fit_name(a["name"], b["name"]):
                    known.append(f"{lib.name}/{name} pin {a['num']}: name {b['name']!r} for {a['name']!r} (cp1252 can't hold "
                                 f"{AL.not_cp1252(a['name'])!r}; the SchLib pin record has no Unicode copy)")
                    b = dict(b, name=a["name"])
                if a["num"] != b["num"] or a["name"] != b["name"] or bad:
                    probs.append(f"{lib.name}/{name} pin {a['num']}: " + ", ".join(f"{k} {b[k]} != {a[k]}" for k in bad)
                                 + ("" if a["name"] == b["name"] else f" name {b['name']!r} != {a['name']!r}"))
    return probs


def compare(folder):
    """-> {"checked": n, "problems": [...], "unreadable": [...], "known": [...]} for every library under folder that
    has a recipe. known: expected differences (best_fit_name) that are reported but are not problems."""
    folder = Path(folder)
    rep = {"checked": 0, "problems": [], "unreadable": [], "known": []}
    for rel, rp in recipes(folder):
        if lib_state(folder / rel, rp, save=False) == "new":   # still ecadlib's own bytes: Altium has not built it, so
            rep.setdefault("not_built", []).append(str(rel))   # matching its recipe proves nothing
        try:
            rep["problems"] += compare_one(folder / rel, rp, known=rep["known"])
            rep["checked"] += 1
        except (ValueError, OSError) as e:
            rep["unreadable"].append(f"{rel}: {e}")
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib altium-native", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write", help="collect the recipes of a library folder and write the Altium script project")
    w.add_argument("folder")
    w.add_argument("--out", help="where the script project goes (default: the library folder)")
    w.add_argument("--rebuild-all", action="store_true",
                   help="build every library again, also ones already built and ones changed in Altium since")
    c = sub.add_parser("compare", help="compare the libraries Altium saved with their recipes")
    c.add_argument("folder")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not Path(a.folder).is_dir():            # a typo: never created, never a pass
        print(f"ecadlib altium-native: {a.folder}: no such folder (give the library folder dblib-sync or altium-pkg "
              "wrote)", file=sys.stderr)
        return 2
    if a.cmd == "compare" and not recipes(a.folder):
        print(f"ecadlib altium-native: {a.folder}: no build recipes (*{EXT}) in it, so nothing to compare (give the "
              "library folder dblib-sync or altium-pkg wrote)", file=sys.stderr)
        return 2
    if a.cmd == "write":
        from . import held_out as HO           # a run's folder: Altium builds only what the run released
        plan = HO.plan_of(a.folder)
        used = HO.used(plan) if plan else {}
        stays = {rel: why for rel, _ in recipes(a.folder) for f in [Path(a.folder) / rel]
                 for why in [used.get(f.name.lower(), ("", HO.UNUSED) if HO.run_at(f) else None)] if why}
        rep = write(a.folder, a.out, a.rebuild_all, leave=[Path(a.folder) / rel for rel in stays])
        print(f"{len(rep['libraries'])} libraries in {Path(rep['out']) / BUILD}"
              + (f"; {len(rep['up_to_date'])} already built by Altium" if rep["up_to_date"] else ""))
        for rel in rep["edited"]:
            print(f"  kept {rel}: {EDITED_NOTE}")
        for rel, (_, why) in stays.items():
            print(f"  left out {rel.as_posix()}: {why}")
        if not plan and rep["libraries"] and not any(Path(a.folder).glob("*_sync.json")) and not (Path(a.folder) / "altium_pkg.json").is_file():
            print("  note: no plan.json, DbLib or package says whose files these are (a copy of a librarian run's models/ holds "
                  "its held parts too), so nothing says which of these parts are released")
        for cmd, what in HO.next_steps(plan, [st for st, _ in stays.values()]):
            print(f"  next: {cmd}   {what}")
        print(f"In Altium: File > Open {Path(rep['out']) / PROJECT}, then File > Run Script > BuildLibrariesInAltium")
        return 0 if rep["libraries"] or rep["up_to_date"] or rep["edited"] else 1
    rep = compare(a.folder)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"{rep['checked']} libraries checked, {len(rep['problems'])} differences, {len(rep['unreadable'])} unreadable")
        if rep.get("not_built"):
            print(f"{len(rep['not_built'])} of them not built by Altium yet (still ecadlib's own files, which match "
                  "their recipes by construction): open the script project in Altium and run BuildLibrariesInAltium first")
        for p in rep["problems"] + rep["unreadable"]:
            print("  " + p)
        if rep["known"]:
            print(f"{len(rep['known'])} known differences (not errors):")
            for p in rep["known"]:
                print("  " + p)
    if rep["problems"] or rep["unreadable"]:
        return 1
    return 2 if rep.get("not_built") and len(rep["not_built"]) >= rep["checked"] else 0


if __name__ == "__main__":
    sys.exit(main())
