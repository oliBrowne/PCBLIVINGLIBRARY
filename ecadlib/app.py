"""Shared actions behind every front end (web UI, MCP server, `ecadlib` CLI).

A Workspace is one folder on the user's machine:

    <root>/uploads/<stamp>-<rand>/<name>  BOMs dropped into the UI, one folder per upload (never overwritten)
                                          (<stamp>-<rand>-assistant when an assistant sent it over MCP)
    <root>/footprints/ecadlib.pretty/     footprints the user approved (indexed like any other library)
    <root>/altium_models/PcbLib|SchLib/   Altium binaries: approved footprints, converted library footprints,
                                          generic R/C symbols (what an Altium 365 release uploads)
    <root>/reports/                       triage .md/.csv, plus .json (the full result, for triage_history)
    <root>/altium/                        DbLib export
    <root>/altium365/                     release plan + push reports
    <root>/librarian/<bom>/               librarian output: models, plan.json, review and release-check reports
    <root>/http_cache/                    provider responses

Each action returns plain JSON-able dicts so the UI and the MCP server can share it."""
import contextlib, datetime, hashlib, html, itertools, json, math, os, re, secrets
from pathlib import Path

import pandas as pd

from . import bom_triage as T, footprint_gen as F, providers as P, rules as RU, sexpr
from .fsutil import portable_stem, report_file, short_stem, write_text_atomic
from .httpcache import CachedHTTP
from .kicad_index import KiCadIndex
from . import userconfig as UC


UPLOAD_DIR = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}(?:-assistant)?")      # the folder save_upload makes for each upload
WIN_DEVICE = re.compile(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?")   # Windows device names, any suffix
STYLE_OFFLINE = "--offline: the model is not asked to write the house style guide; run without --offline to have it write it"
WAITING = "waiting for the librarian run to finish"


class LibraryBusy(ValueError):
    """Another run (a librarian run, a publisher, a CLI change-control step) holds this library's lock. A request that
    must rewrite library files waits for it as a job (the web UI queues it: ui.server); folder: the plan folder."""

    def __init__(self, msg, folder):
        super().__init__(msg)
        self.folder = Path(folder)


class Workspace:
    def __init__(self, root="ecadlib_workspace", libs=(), providers=None, offline=False):
        self.root = Path(root).resolve()
        from . import migrate as MG                      # files from a newer ecadlib: one clear error, nothing misread
        MG.guard_tree(self.root)
        self.ensure_folders()
        self.gen_dir = self.root / "footprints" / "ecadlib.pretty"
        self.models = self.root / "altium_models"
        self.libs = [str(Path(l).resolve()) for l in libs]
        self.provider_names = providers or [c.name for c in P.ALL]
        self._providers_given = bool(providers)          # else [providers] order in the rules decides (ecadlib.plugins)
        self.offline = offline

    def ensure_folders(self):
        """The workspace folders, made again when the folder was deleted or moved while a front end runs."""
        for d in ("uploads", "reports", "altium", "altium365", "footprints/ecadlib.pretty",
                  "altium_models/PcbLib", "altium_models/SchLib"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ paths
    def safe_name(self, name, strict=False, what="footprint"):
        """A plain file name. Uploads keep only their base name; footprint / symbol names (strict; what names which in
        the refusal) with a path separator are refused, so "SOIC-8/TI_D" can't quietly become "TI_D" and collide
        with another part."""
        name = str(name)
        if strict and ("/" in name or "\\" in name):
            plain = re.sub(r"[/\\]+", "_", name)
            raise ValueError(f"{what} name {name!r} contains a path separator; use a plain name such as {plain!r}")
        base = re.split(r"[/\\]", name)[-1]
        stem, suf = os.path.splitext(base)                 # the suffix picks the reader: never lose it ('部品表.xlsx')
        if not re.fullmatch(r"\.[A-Za-z][A-Za-z0-9_]{0,11}", suf):   # not a file type ('P2.54mm_Vertical'): no split
            stem, suf = base, ""
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
        if not stem.strip("_-"):
            stem = "bom" if suf else "bom.csv"
        return stem[:120 - len(suf)] + suf

    def inside(self, path):
        """Resolve a workspace-relative path, refusing anything outside the workspace."""
        p = (self.root / path).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError("path outside workspace")
        return p

    def rel(self, p):
        return Path(p).resolve().relative_to(self.root).as_posix()

    def _bom_path(self, bom):
        return Path(bom) if Path(bom).is_absolute() else self.inside(bom)

    def _index(self):
        own = str(self.root / "footprints")          # generated here: never ahead of a trusted land a line names
        return KiCadIndex(self.libs + [own], generated=[own])

    def _read_bom(self, bom_path):
        try:
            found = bom_path.is_file()
        except OSError:                                    # name too long, ...
            found = False
        if not found:
            raise ValueError(f"BOM not found: {bom_path.name[:80]} is not a file in the workspace{self._known_boms()}")
        head = bom_path.read_bytes()[:4096]                # UTF-16 with a byte-order mark: Excel "Unicode Text", fine
        if (bom_path.suffix.lower() not in (".xlsx", ".xlsm", ".xls", ".schdoc", ".prjpcb", ".bomdoc")
                and b"\0" in head and head[:2] not in (b"\xff\xfe", b"\xfe\xff") and not T.utf16_without_bom(head)):
            raise ValueError(f"{bom_path.name} looks like a binary file, not a CSV; export the BOM as CSV or XLSX")
        try:
            fence = self._fence(bom_path)                                                  # an uploaded / workspace
            lines, mapping = T.read_bom(bom_path, RU.bom_columns(self.rules()), root=fence)  # schematic's sub-sheets stay
                                                                                             # in the workspace
        except Exception as e:                        # pandas/csv/zip errors -> one message a person can act on
            if type(e) in (ValueError, T.NotABom):    # the reader's own words: no exception name, no server path
                raise ValueError(f"couldn't read {bom_path.name} as a BOM: "
                                 + str(e).replace(str(bom_path), bom_path.name).replace(f"{bom_path.name}: ", "", 1)) from e
            raise ValueError(f"couldn't read {bom_path.name} as a BOM table ({type(e).__name__}: {e}). "
                             "Save it as CSV or XLSX with a header row.") from e
        if not lines or not {"designator", "mpn", "value"} & set(mapping):
            raise ValueError(f"no BOM lines found in {bom_path.name}: it needs a header row with columns such as "
                             "Designator, Quantity and Manufacturer Part Number, followed by at least one part")
        return lines, mapping

    def _key(self, bom_path):
        """Report and plan folder name for a BOM: its stem for BOMs in uploads/; for an upload
        (uploads/<stamp>-<rand>/<name>) its file name as <stem>@<type>, so uploading BOM.csv again (the next day's
        revision) continues the same librarian plan, change-control ledger and sign-offs, as a CLI re-run on one -o
        folder does ('@' never comes out of safe_name, so no flat upload or other key can be the same); a plan made
        before that (librarian/<stem>_<upload folder>) keeps its key, so it stays readable; plus a short hash of the
        full path for any other location, so /projA/BOM.csv and /projB/BOM.csv don't share (and overwrite) one triage. A named
        folder (uploads/demo/) keeps <stem>_<folder>."""
        bom_path = Path(bom_path).resolve()
        h = hashlib.sha1(os.fsencode(str(bom_path))).hexdigest()[:8]   # the path as bytes: also a C-locale non-ASCII one
        if bom_path.parent == self.root / "uploads":
            # a flat uploads/<stem>_<dir>.csv would share uploads/<dir>/<stem>.*'s key (and its librarian folder,
            # plan and sign-offs): uploads now always go in a folder, so the flat file gives way and gets a hash
            for d in (bom_path.parent.iterdir() if "_" in bom_path.stem else ()):
                if (d.is_dir() and bom_path.stem.endswith(f"_{d.name}")
                        and any(f.is_file() and f.stem == bom_path.stem[:-len(d.name) - 1] for f in d.iterdir())):
                    return f"{bom_path.stem}_{h}"
            return bom_path.stem
        if bom_path.parent.parent == self.root / "uploads":
            old = f"{bom_path.stem}_{bom_path.parent.name}"           # one plan per upload (until UX-16)
            if (not UPLOAD_DIR.fullmatch(bom_path.parent.name)       # uploads/demo/ and other named folders
                    or (self.root / "librarian" / old).is_dir()
                    or (self.root / "reports" / f"triage_{old}.csv").is_file()):
                return old
            return f"{bom_path.stem}@{bom_path.suffix.lstrip('.').lower()}"
        return f"{short_stem(bom_path.stem)}_{h}"

    def _triage_csv(self, bom_path):
        return self.root / "reports" / f"triage_{self._key(bom_path)}.csv"

    def _triage_frame(self, bom_path):
        tri = self._triage_csv(bom_path)
        return pd.read_csv(tri, dtype=str).fillna("") if tri.exists() else None

    # ------------------------------------------------------------------ actions
    def info(self):
        http = CachedHTTP(self.root / "http_cache", offline=True)
        index = self._index()
        return {"workspace": str(self.root), "libs": self.libs, "offline": self.offline,
                "symbols": len(index.symbols), "footprints": len(index.footprints),
                "providers": [{"name": c.name, "auth": c.auth, "enabled": c.name in self.provider_names,
                               "configured": c(http).configured()} for c in P.ALL],
                "altium365": {"token": bool(UC.secret("NEXAR_TOKEN"))},
                "rules": (lambda f: self._label(f) if f else None)(self.rules_in_use()),
                "altium_models": {k: sorted(p.stem for p in (self.models / k).glob(f"*.{k}")) for k in ("PcbLib", "SchLib")},
                "boms": (boms := self._uploaded_boms()), "planned": [b for b in boms if self.has_plan(b)]}

    def has_plan(self, bom):
        """Whether the librarian has made a plan for this BOM (ecadlib demo / librarian / the UI's Fill)."""
        try:
            return (self._librarian_dir(self._bom_path(bom)) / "plan.json").is_file()
        except (OSError, ValueError):
            return False

    def _known_boms(self, most=8):
        """". BOMs in this workspace: ..." for an error about a wrong BOM path, or "" (none uploaded)."""
        boms = self._uploaded_boms()
        more = f" and {len(boms) - most} more (workspace_info lists them)" if len(boms) > most else ""
        return f". BOMs in this workspace: {', '.join(b[:120] for b in boms[:most])}{more}" if boms else ""

    def _no_plan(self, bom, first="run the librarian (Fill missing parts) first"):
        """The error for a BOM with no librarian plan: a path that is no file is said as that, not as a missing plan."""
        p = self._bom_path(bom)
        try:
            found = p.is_file()
        except OSError:                                    # name too long, ...
            found = False
        return ValueError(f"no librarian plan for this BOM yet: {first}" if found else
                          f"BOM not found: {str(bom)[:200]!r} is not a file{self._known_boms()}")

    def _uploaded_boms(self):
        """uploads/<name> (older workspaces) and uploads/<stamp>-<rand>/<name>, newest upload folder first.
        Links are skipped, so nothing outside the workspace is listed."""
        up = self.root / "uploads"
        flat = sorted(p for p in up.iterdir() if p.is_file() and not p.is_symlink())
        nested = [f for d in sorted((d for d in up.iterdir() if d.is_dir() and not d.is_symlink()), reverse=True)
                  for f in sorted(d.iterdir()) if f.is_file() and not f.is_symlink() and f.name[0] != "."]
        return [self.rel(p) for p in nested + flat if self._is_inside(p)]

    def _fence(self, p):
        """The workspace when p is in it, else None: a project in the workspace (an uploaded one) only reads the
        schematics and device sheets in the workspace, not a '..\\..\\x.SchDoc' it names."""
        return self.root if self.root in Path(p).resolve().parents else None

    def _is_inside(self, p):
        try:
            self.inside(p)
            return True
        except ValueError:
            return False

    def save_upload(self, filename, data: bytes, by=None):
        """Store an uploaded BOM as uploads/<UTC stamp>-<random>/<plain file name> and return that path. Every
        upload gets its own new folder, so the earlier upload's file is never overwritten. Its triage report and
        librarian plan are keyed by the file name (_key): BOM.csv uploaded again continues the same plan, so change
        control holds what changed since the parts were released and the sign-offs stay. The file keeps its
        (sanitised) name. by = "assistant": it came over MCP, which is kept beside it (ds_assistant.mark_bom): nobody
        chose its links, so none is taken for the person's own, nor may one point into their own network
        (bom_triage.not_the_persons). Its folder ends in -assistant, which is how the page's list tells."""
        if not data:
            raise ValueError(f"{filename} is empty")
        name = self.safe_name(filename)
        if WIN_DEVICE.fullmatch(name):                # con.csv, NUL.xlsx: a device on Windows (the BOM would be lost)
            name = "_" + name
        # only BOMs belong here: a program stored here could be named as the Altium menu's command (MCP altium_menu)
        if re.search(r"\.(?:exe|com|bat|cmd|ps1|psm1|vbs|vbe|js|jse|wsf|wsh|msi|msp|dll|scr|cpl|lnk|hta|pif|reg)[ .]*$",
                     name, re.I):
            raise ValueError(f"{filename}: a program or script is not a BOM (upload a .csv, .xlsx or .txt file)")
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        for _ in range(20):
            d = self.root / "uploads" / f"{stamp}-{secrets.token_hex(3)}{'-assistant' if by == 'assistant' else ''}"
            try:
                d.mkdir()                             # atomic: a folder another upload made is never reused
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError("couldn't make a new upload folder; try again")
        p = d / name
        if by == "assistant":                         # (before the BOM itself: never one without its mark)
            from . import ds_assistant as DA
            DA.mark_bom(p)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return self.rel(p)

    def triage(self, bom, progress=None, lock=None, user=None, offline=None):
        """Triage a BOM (workspace-relative or absolute path). Writes reports/triage_<stem>.{md,csv,json}; the
        .json is the whole result plus when and by whom (user), which triage_history lists and opens again.
        progress(done, total, label) is called before each line, for UIs that show a progress bar.
        lock, if given, is held only while the reports are written: the lookups are network-bound and
        must not block other workspace actions. offline: True looks nothing up online (the cache only) whatever the
        workspace's setting (the bundled sample, which promises no network)."""
        bom_path = self._bom_path(bom)
        http = CachedHTTP(self.root / "http_cache", min_interval=1.0, offline=self.offline if offline is None else offline)
        provs = [c(http) for c in self._provider_classes()]
        lines, mapping = self._read_bom(bom_path)
        index = self._index()
        rows, dup = [], T.shared_designators(lines)  # R3 on two lines: only the whole BOM can say
        for i, ln in enumerate(lines, 1):            # one line at a time so long lookups can report progress
            if progress:
                progress(i - 1, len(lines), ln.get("mpn") or ln.get("value") or ln.get("designator", ""))
            r = T.triage([ln], index, provs, http, shared={1: dup[i]} if i in dup else {})[0]
            r["line"] = i
            rows.append(r)
        if progress:
            progress(len(lines), len(lines), "writing report")
        stem = self.root / "reports" / f"triage_{self._key(bom_path)}"
        with lock or contextlib.nullcontext():
            counts = T.write_reports(rows, mapping, provs, http, stem, bom_path.name)
            from . import ds_assistant as DA         # (the report can be run as a BOM: it is whose the BOM is)
            DA.mark_bom(report_file(stem, ".csv"), DA.assistant_bom(bom_path, self.root))
            out = {"bom": self.rel(bom_path) if self.root in bom_path.resolve().parents else str(bom_path),
                   "mapping": mapping, "rows": rows,
                   "counts": {k: int(v) for k, v in counts.items()},
                   "reports": [self.rel(report_file(stem, ".md")), self.rel(report_file(stem, ".csv"))]}
            meta = {"id": self._key(bom_path), "name": bom_path.name, "finished": _now(), "user": user or None}
            tmp = stem.with_name(stem.name + f".{os.getpid()}.{secrets.token_hex(3)}.tmp")
            tmp.write_text(json.dumps({**meta, **out}, default=str), encoding="utf-8")
            os.replace(tmp, report_file(stem, ".json"))
        return {**out, **meta}

    # ------------------------------------------------------------------ past triages (read-only)
    def _triage_files(self):
        """{id: (json or None, csv or None)} of every triage report in reports/ (id = the BOM's report key)."""
        out = {}
        for f in (self.root / "reports").glob("triage_*"):
            if f.suffix in (".json", ".csv") and f.is_file() and not f.is_symlink() and self._is_inside(f):
                j, c = out.get(f.stem[len("triage_"):], (None, None))
                out[f.stem[len("triage_"):]] = (f, c) if f.suffix == ".json" else (j, f)
        return out

    def triage_history(self, limit=200):
        """Finished triages in this workspace, newest first: id, BOM, file name, when, who ran it,
        status counts and report links. Older triages that only left a .csv are listed too (no BOM / user)."""
        items = []
        for tid, (j, c) in self._triage_files().items():
            try:
                if j:
                    d = self._triage_json(j)
                    it = {k: d.get(k) for k in ("bom", "name", "finished", "user", "counts")}
                    it["lines"] = len(d.get("rows") or [])
                    it["reports"] = d.get("reports") or []
                elif c:
                    rows = pd.read_csv(c, dtype=str).fillna("")
                    st = rows["status"].value_counts() if "status" in rows else {}
                    it = {"bom": None, "name": tid, "user": None, "lines": len(rows),
                          "counts": {k: int(v) for k, v in dict(st).items()},
                          "finished": _now(c.stat().st_mtime),
                          "reports": [self.rel(x) for x in (c.with_suffix(".md"), c) if x.exists()]}
                else:
                    continue
            except (ValueError, OSError, KeyError, pd.errors.ParserError, pd.errors.EmptyDataError):
                continue                                  # a damaged report must not hide the others
            it["id"], mtime = tid, max(x.stat().st_mtime_ns for x in (j, c) if x)
            it["bom_exists"] = bool(it["bom"]) and self._is_inside(it["bom"]) and self.inside(it["bom"]).is_file()
            items.append((it.get("finished") or "", mtime, it))
        items.sort(key=lambda x: x[:2], reverse=True)                # same second: the file written last first
        return {"triages": [x[2] for x in items[:limit]], "total": len(items)}

    @staticmethod
    def _triage_json(f):
        """A saved triage (reports/triage_<id>.json) in the shape triage() writes, else ValueError (damaged)."""
        d = json.loads(f.read_text(encoding="utf-8"))
        if not (isinstance(d, dict) and isinstance(d.get("rows"), list) and all(isinstance(r, dict) for r in d["rows"])
                and isinstance(d.get("counts") or {}, dict)):
            raise ValueError(f"{f.name} is damaged: not a saved triage")
        return d

    def triage_result(self, tid):
        """One finished triage by its id (from triage_history), in the shape triage() returns. Read-only: the id
        is only matched against the reports that exist, never turned into a path."""
        f = self._triage_files().get(str(tid or ""))
        if not f:
            raise KeyError(f"no triage {tid!r} in this workspace")
        j, c = f
        if j:
            d = self._triage_json(j)
            d["id"] = tid
            return d
        rows = pd.read_csv(c, dtype=str).fillna("").to_dict("records")
        for r in rows:
            with contextlib.suppress(ValueError, KeyError):
                r["line"] = int(r["line"])
        st = pd.Series([r.get("status", "") for r in rows]).value_counts() if rows else {}
        return {"id": tid, "bom": None, "name": tid, "user": None, "finished": _now(c.stat().st_mtime), "mapping": {},
                "rows": rows, "counts": {k: int(v) for k, v in dict(st).items()},
                "reports": [self.rel(x) for x in (c.with_suffix(".md"), c) if x.exists()]}

    def preview_footprint(self, spec, density=None):
        """Run the IPC-7351B generator without saving. Returns numbers, pads and an SVG drawing."""
        if isinstance(spec, str):
            spec = json.loads(spec)
        if not isinstance(spec, dict) or not spec.get("name"):
            raise ValueError("the package spec needs at least a \"name\"")
        try:
            F.validate(spec)
            text, rep = F.build(spec, RU.density_for(spec, self.rules(), density))
        except KeyError as e:                         # no jsonschema installed: the generator finds the gap itself
            raise ValueError(f"the package spec is missing {e.args[0]!r}") from e
        except Exception as e:
            if type(e).__name__ != "ValidationError":
                raise
            where = "/".join(map(str, e.absolute_path))
            raise ValueError(f"the package spec isn't valid{' at ' + where if where else ''}: {e.message}") from e
        sexpr.parse(text)
        if F.land_lacks(spec):
            rep["warning"] = "; ".join(filter(None, [rep.get("warning"), F.land_lacks(spec)]))
        name = portable_stem(self.safe_name(spec["name"], strict=True))   # CON.kicad_mod is a Windows device
        return {"name": spec["name"], "report": rep, "kicad_mod": text, "svg": footprint_svg(rep, kicad_mod=text),
                "exists": (self.gen_dir / f"{name}.kicad_mod").exists()}

    def preview_symbol(self, pins, name="PART", split=None, stack=None, save=False, overwrite=False):
        """IC symbol with pins grouped by function (ecadlib.symbol_layout) under the workspace rules' [symbols].
        pins: [{num, name, type?, group?}] or a CSV/JSON path. Returns groups, parts, problems and an SVG; save=True
        also writes <workspace>/altium_models/SchLib/<name>.SchLib (refused if it exists unless overwrite)."""
        from . import altium_lib, symbol_layout as SL
        if isinstance(pins, str):
            p = self._bom_path(pins)
            name_, pins, _ = SL.load_pins(p)
            name = name if name != "PART" else name_
        sec = dict(self.rules()["symbols"])
        sec.update({k: v for k, v in (("split_pins", split), ("stack_power", stack)) if v is not None})
        sym = SL.build(name, pins, rules={"symbols": sec})
        groups = {}
        for q in SL.arrange_pins(pins, {"symbols": sec}):
            groups.setdefault(f"{chr(64 + q['unit'])}:{q['side']}:{q['group']}", []).append(q["num"])
        out = {"name": name, "pins": len(pins), "parts": sym.get("parts", 1), "groups": groups,
               "problems": SL.check(sym, sec["grid"]), "svg": SL.svg(sym)}
        if save:
            f = self.models / "SchLib" / (altium_lib.file_stem(self.safe_name(name, strict=True, what="symbol")) + ".SchLib")
            if f.exists() and not overwrite:
                raise FileExistsError(f"{f.name} is already in the workspace; save again with overwrite to replace it")
            f.parent.mkdir(parents=True, exist_ok=True)
            out["file"] = self.rel(altium_lib.write_schlib(f, [sym]))
        return out

    def approve_footprint(self, spec, density=None, overwrite=False):
        """Save the generated footprint into the workspace library (KiCad .kicad_mod + Altium .PcbLib),
        where triage and the Altium 365 plan will find it. Refuses to replace an existing one unless overwrite."""
        from . import altium_lib
        spec_obj = json.loads(spec) if isinstance(spec, str) else spec
        if not isinstance(spec_obj, dict) or not spec_obj.get("name"):
            raise ValueError("the package spec needs at least a \"name\"")
        name = portable_stem(self.safe_name(spec_obj["name"], strict=True))   # CON -> CON_: a file, not the console
        spec_obj = dict(spec_obj, name=name)      # the footprint inside both files is named as the files (the index
        res = self.preview_footprint(spec_obj, density)                   # and the plan go by the file name)
        p = self.gen_dir / f"{name}.kicad_mod"
        if p.exists() and not overwrite:
            raise FileExistsError(f"{name} is already in the workspace library; approve again with overwrite to replace it")
        p.write_text(res["kicad_mod"], encoding="utf-8", newline="\n")
        (self.gen_dir / f"{name}.json").write_text(json.dumps(spec_obj, indent=2), encoding="utf-8")  # keep the source dimensions
        files = [self.rel(p)]
        warnings = [f"{c['rule']}: {c['message']}" for c in res["report"].get("checks", []) if c["level"] == "error"]
        try:
            rules = self.rules()
            fp, _ = altium_lib.footprint_from_spec(spec_obj, RU.density_for(spec_obj, rules, density))
            files.append(self.rel(altium_lib.write_pcblib(self.models / "PcbLib" / f"{name}.PcbLib", [fp], RU.layers(rules))))
        except Exception as e:
            warnings.append(f"Altium .PcbLib not written: {type(e).__name__}: {e}")
        return {"name": name, "path": files[0], "files": files, "warnings": warnings, "report": res["report"]}

    # ---- a footprint or symbol an assistant asks to save over MCP (review 2026-12-06, M1): what the person is shown
    def footprint_name(self, spec):
        """(the spec as a dict, named as its files will be) for approve_footprint, or ValueError."""
        spec_obj = json.loads(spec) if isinstance(spec, str) else spec
        if not isinstance(spec_obj, dict) or not spec_obj.get("name"):
            raise ValueError("the package spec needs at least a \"name\"")
        name = portable_stem(self.safe_name(spec_obj["name"], strict=True))
        return dict(spec_obj, name=name)

    def footprint_saved(self, spec, density=None):
        """approve_footprint's result when the workspace library already holds exactly this footprint (the same
        .kicad_mod text from the same dimensions), else None: saving it again changes nothing."""
        spec = self.footprint_name(spec)
        p = self.gen_dir / f"{spec['name']}.kicad_mod"
        res = self.preview_footprint(spec, density)
        try:
            same = p.read_text(encoding="utf-8") == res["kicad_mod"] and \
                json.loads((self.gen_dir / f"{spec['name']}.json").read_text(encoding="utf-8")) == spec
        except (OSError, ValueError):
            same = False
        if not same:
            return None
        files = [self.rel(p)] + [self.rel(f) for f in [self.models / "PcbLib" / f"{spec['name']}.PcbLib"] if f.exists()]
        return {"name": spec["name"], "path": files[0], "files": files, "warnings": [], "report": res["report"],
                "saved": "already in the workspace library, unchanged"}

    def trusted_footprint(self, name):
        """Where a footprint of this name already comes from that parts are released on without a person: "ecadlib's
        standard package table", "KiCad's library" (every name of kicad-footprints, as shipped with ecadlib) or a
        KiCad library folder this workspace was given; None when no such library has the name. Names are compared
        without case, as file names are on Windows and macOS."""
        homes = self._footprint_homes(name)
        return homes[0] if homes else None

    def _footprint_homes(self, name):
        from . import stdparts as SP
        low, out = str(name).lower(), []
        if any(n.lower() == low for n in SP.packages()):
            out.append("ecadlib's standard package table")
        if any(n.lower() == low for n in SP.kicad_names()):
            out.append("KiCad's library")
        elif self.libs:
            hit = next((k for k in KiCadIndex(self.libs).footprints if k.split(":")[-1].lower() == low), None)
            if hit:
                out.append(f"your KiCad library {hit.split(':')[0]}")
        return out

    def footprint_facts(self, spec, density=None):
        """What a person is shown before a footprint an assistant generated is saved into the workspace library: the
        pad count, each pad's number and place (y up, as a drawing is read), pitch, land span (toe to toe) and body from the spec as the generator builds it, and whether the
        workspace, KiCad's library or the standard table has a footprint of that name. The parts of the workspace's
        plans that would take it are not recorded here: the page works them out when it shows the request
        (confirm._takers), from the plans as they are then."""
        from .fsutil import network_path
        spec = self.footprint_name(spec)
        if network_path(spec.get("model_3d") or ""):
            raise ValueError(f"model_3d {str(spec['model_3d'])[:80]!r} is on another computer (a network path): KiCad would "
                             "ask that computer for it whenever the footprint is opened. Give a file on this computer, "
                             "or leave model_3d out")
        name, rep = spec["name"], self.preview_footprint(spec, density)["report"]

        def nom(v):
            if isinstance(v, dict):
                v = v.get("nom", (v["min"] + v["max"]) / 2 if isinstance(v.get("min"), (int, float))
                          and isinstance(v.get("max"), (int, float)) else v.get("max"))
            return round(float(v), 3) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        homes = self._footprint_homes(name)
        std = "ecadlib's standard package table" in homes
        ep = rep.get("EP")                       # (L, W, paste note): the exposed pad, not listed in rep["pads"]
        ep = [nom(ep[0]), nom(ep[1])] if isinstance(ep, (tuple, list)) and len(ep) >= 2 else []
        two_sided = spec.get("pins_top_bottom") == 0     # a DFN's rows left and right: no toe-to-toe span top to bottom
        return {"pads": len(rep.get("pads") or []) + bool(ep), "exposed_pad": ep,
                "pad_list": [[str(p["num"]), round(p["x"], 3), round(-p["y"], 3)] for p in rep.get("pads") or []],
                "pitch": nom(spec.get("pitch")), "type": str(rep.get("type") or ""),
                "span": [x for x in (nom(rep.get("Z")), None if two_sided else nom(rep.get("Zy"))) if x is not None],
                "body": [x for x in (nom(spec.get("body_length")), nom(spec.get("body_width"))) if x is not None],
                "in_workspace": (self.gen_dir / f"{name}.kicad_mod").exists(), "in_standard": std,
                "in_kicad": any(h != "ecadlib's standard package table" for h in homes),
                "warnings": [f"{c['rule']}: {c['message']}" for c in rep.get("checks", []) if c.get("level") == "error"]}

    def _checked_plan(self, bom_path, nothing, then):
        """The librarian's plan.json for a BOM: the only list of parts anything leaves the workspace by. A BOM the
        librarian has not run for is refused: no part in it is built or release-checked, whatever files there are."""
        plan = self._librarian_dir(bom_path) / "plan.json"
        if not plan.is_file():
            raise ValueError(f"{nothing} for {bom_path.name}: the librarian has not run for it, so no part is "
                             "built or release-checked. Run the librarian first (Fill the library in the web UI, "
                             f"librarian_run in MCP, `ecadlib librarian` on the command line), then {then}.")
        return plan

    def build_altium_models(self, bom):
        """Write the Altium files of a BOM's released parts from your KiCad libraries, into altium_models/:
        footprints in the KiCad libraries are converted to .PcbLib (kicad_import's converter and 3D body, as
        the librarian does: a height and a body from the package tables, offline), and generic
        Resistor/Capacitor symbols are written as .SchLib. IC symbols are not generated here. After the librarian only,
        and a footprint no released part uses is left out (skipped says why). notes: per footprint, what to check (no
        3D height known, approximations). next: these are loose files, no parts: how the parts themselves go to Altium."""
        from . import altium_lib, held_out as HO, kicad_import as K
        bom_path = self._bom_path(bom)
        self._read_bom(bom_path)
        used = HO.used(self._checked_plan(bom_path, "no Altium files built", "build them"), self.rules())
        tri = self._triage_frame(bom_path)
        if tri is None:
            self.triage(bom)
            tri = self._triage_frame(bom_path)
        index, done, skipped, layers, notes = self._index(), [], [], RU.layers(self.rules()), []
        for key in dict.fromkeys(k.split(" ")[0] for k in tri["local_footprint"] if k):
            ref = key.split(":")[-1]
            out = self.models / "PcbLib" / f"{ref}.PcbLib"
            stays = used.get(out.name.lower(), ("", HO.UNUSED))
            if stays:
                skipped.append(f"{ref}: {stays[1]}")
                continue
            if out.exists():
                done.append(ref)
                continue
            hit = index.footprints.get(key) or index.footprint(key)[1]
            if not hit:
                skipped.append(f"{ref}: not found in indexed libraries")
                continue
            try:
                said = []
                fp, t = K.convert_footprint(Path(hit["path"]).read_text(encoding="utf-8"), None, "", said)
                held = K.lost_copper_hold(ref, said)
                if held:                             # held, not written: the .PcbLib would lack copper (R-FX9-1)
                    skipped.append(held)
                    continue
                try:
                    K.add_body(fp, t, None, None, False, said, gen_step=True)
                except ValueError as e:              # no height known: the footprint is still right, the body is not
                    said.append(f"no 3D body: {e}")  # there; say so instead of a silent HEIGHT 0
                altium_lib.write_pcblib(out, [fp], layers)
                done.append(ref)
                notes += [f"{ref}: {n}" for n in said if "no 3D body" in n or "verify" in n]
            except Exception as e:
                skipped.append(f"{ref}: {e}")
        for name, make in (("Resistor", altium_lib.resistor_symbol), ("Capacitor", altium_lib.capacitor_symbol)):
            out = self.models / "SchLib" / f"{name}.SchLib"
            if not out.exists():
                altium_lib.write_schlib(out, [make()])
        return {"footprints": done, "skipped": skipped, "notes": notes,
                "symbols": sorted(p.stem for p in (self.models / "SchLib").glob("*.SchLib")),
                "next": "These are loose files to look at in Altium or to copy from. To place the released parts, export the "
                        "DbLib or push to Altium 365: both use the files the librarian built and checked, not these."}

    def export_dblib(self, bom):
        """Write the Altium DbLib for a BOM from the librarian's plan through dblib-sync, into altium/<BOM>/ (ready
        parts only, their .SchLib/.PcbLib copied beside the DbLib), as `ecadlib dblib-sync` does. A BOM the librarian
        has not run for is refused: its rows would name .SchLib / .PcbLib files that are not built and no part in it was
        release-checked."""
        bom_path = self._bom_path(bom)
        self._read_bom(bom_path)                      # same friendly error as triage for unreadable files
        plan = self._checked_plan(bom_path, "no DbLib written", "export the DbLib")
        from . import altium_dblib_sync as DS         # held parts stay out, as in `ecadlib dblib-sync`
        to = self.root / "altium" / self._key(bom_path)
        rep = DS.sync(plan, to)
        act = lambda a: [r["name"] for r in rep["results"] if r.get("action") == a and r.get("kind", "part") == "part"]
        files = sorted(p for p in to.iterdir() if p.is_file()) if to.is_dir() else []   # every part held: none
        parts = act("added") + act("updated") + act("up_to_date")      # by name: MCP test 2026-12-01, an agent
        # told only "written: 1" could not say which part was in the library
        # not written, with why: a model file or the table open in Altium (Windows), a model that does not read back
        failed = [{"name": r["name"], "reason": r.get("detail") or "not written"} for r in rep["results"]
                  if r.get("action") == "error"]
        warning = "; ".join(filter(None, [rep.get("warning"), *rep["kept_edits"]]))   # (a library changed in Altium: left)
        return {"files": [self.rel(p) for p in files], "folder": self.rel(to),
                "from_plan": True, "held": act("held"), "failed": failed, "parts": parts,
                "written": len(parts), "held_in_library": rep.get("held_in_library") or [],
                **({"warning": warning} if warning else {})}

    def export_kicad(self, bom, install=False, for_install=False):
        """Write the KiCad library for a BOM from the librarian's plan (ready parts; held ones stay out), into
        kicad/<BOM>/ as ecadlib_<bom>.kicad_sym, .pretty, .3dshapes, as `ecadlib kicad-export` does. install: also
        put it into KiCad itself (kicad-install: KiCad's own symbol / footprint tables and a path variable for the
        folder, which its 3D model paths then use), so every project sees it. A library put in once keeps its model
        paths on the variable when it is exported again. for_install: the model paths use that variable, and KiCad is
        not touched (the MCP tool kicad_install installs it after the person's yes)."""
        from . import kicad_export as KX, kicad_install as KI
        bom_path = self._bom_path(bom)
        self._read_bom(bom_path)
        plan = self._checked_plan(bom_path, "no KiCad library written", "export it")
        key = self._key(bom_path)
        name = KX.libname("ecadlib_" + (re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_") or "bom"))
        to = self.root / "kicad" / key
        var = KI.var_name(name[len("ecadlib_"):]) if install or for_install else None
        rep = KX.export(plan, to, name, http=CachedHTTP(self.root / "http_cache", offline=self.offline, timeout=60),
                        rules=self.rules_in_use(), log=lambda *a, **k: None, models_var=var)
        out = {"folder": self.rel(to), "library": name, "written": len(rep["parts"]),
               "parts": [p.get("part") if isinstance(p, dict) else str(p) for p in rep["parts"]],
               "held": [s["part"] for s in rep["skipped"]], "errors": [str(e) for e in rep["errors"]],
               "held_in_library": KX.kept_parts(rep),   # held now, and still in the library as exported before
               "warnings": rep.get("warnings") or [], "models_at": rep.get("models_at", "")}
        if install and not rep["errors"]:
            inst = KI.install(to, name, var=var, log=lambda *a, **k: None)
            out["install"] = {"var": inst["var"], "nick": inst["nick"], "warnings": inst["warnings"],
                              "versions": {s: v["status"] for s, v in inst["versions"].items()}}
        return out

    def altium365_plan(self, bom):
        """One workspace component per part of the librarian's plan, with the release check's ready / held verdicts. A
        BOM the librarian has not run for is refused: files of the right names in altium_models/ are not a check."""
        from . import change_gate as CG
        bom_path = self._bom_path(bom)
        self._read_bom(bom_path)
        plan = self._checked_plan(bom_path, "no Altium 365 release planned", "plan the release")
        items = json.loads(plan.read_text(encoding="utf-8"))
        CG.preview_unsettled(plan.parent, items, self.rules())   # writes nothing: an unsettled hand edit shows as held
        for it in items:                              # librarian paths are relative to its output folder
            for k in ("symbol", "footprint"):
                f = it[k].get("file")
                if f and not Path(f).is_absolute():
                    it[k]["file"] = str(plan.parent / f)
        ready = sum(i["status"] == "ready" for i in items)
        return {"items": items, "ready": ready, "total": len(items), "plan": self.rel(plan), "source": "librarian"}

    # ------------------------------------------------------------------ librarian
    def _librarian_dir(self, bom_path):
        return self.root / "librarian" / self._key(bom_path)

    def librarian_run(self, bom, sources=None, allow=(), refresh=None, progress=None, ai=True, offline=None):
        """BOM -> library in one go (ecadlib.librarian): triage, fill every missing symbol and footprint from
        the KiCad libraries, EasyEDA or the datasheet, write Altium models and the plan, run the release check.
        refresh: None resumes (finished parts are skipped), [] redoes everything, [names] redoes those.
        ai=False (the Altium dialog, the KiCad window, the web UI): no paid model call; parts only a datasheet read
        can finish are priced instead, and the summary's "ai" is that quote (ecadlib.ai_cost) or None. The person
        then says yes and ai_read() reads them. offline: True looks nothing up online whatever the workspace's
        setting (the bundled sample in the web UI, as `ecadlib demo`)."""
        from . import librarian as L
        offline = self.offline if offline is None else offline
        bom_path = self._bom_path(bom)
        lines, _ = self._read_bom(bom_path)               # same friendly error as triage for unreadable files
        out = self._librarian_dir(bom_path)
        log, n = [], [0]

        def note(msg):
            log.append(str(msg).strip())
            n[0] += 1
            if progress:
                progress(min(n[0], len(lines)), len(lines), str(msg).strip()[:80])
        if progress:
            progress(0, len(lines), "looking up parts")
        provs = self._librarian_providers()
        reader = None if ai else self._datasheet_reader(out, batch=False, estimate=True, offline=offline)
        items = L.run(str(bom_path), self.libs + [str(self.root / "footprints")], out,
                      list(sources) if sources else None, refresh, False, list(allow), offline,
                      self.root / "http_cache", 0.5, provs, log=note, rules=self.rules(), reader=reader,
                      generated=[str(self.root / "footprints")],
                      # (40 lines on slow part sites said 1/40, and could not be stopped, until all were looked up)
                      lookup=progress and (lambda i, total, label: progress(i, total, f"looking up {label}"[:80])))
        r = self._librarian_summary(bom_path, items, log)
        if not ai:
            from . import ai_cost as AC
            r["ai"] = self._offline_note(AC.quote(reader.last_estimate, self.rules(), key_set=bool(reader.key)))
        return r

    def ai_quote(self, bom, parts=None):
        """The cost of reading the datasheets the librarian plan still needs (ecadlib.ai_cost.quote), sending
        nothing: model, about, at most, the limit. None when no part needs a read."""
        from . import ai_cost as AC, datasheet as D
        out = self._librarian_dir(self._bom_path(bom))
        plan_f = out / "plan.json"
        if not plan_f.exists():
            raise self._no_plan(bom)
        rd = self._datasheet_reader(out, batch=False, estimate=True)
        return self._offline_note(AC.quote(D.estimate_plan(plan_f, rd, set(parts or []) or None), self.rules(),
                                           key_set=bool(rd.key)))

    # ------------------------------------------------------------------ datasheet reads by the calling assistant
    def _assistant_rules(self):
        """The rules in use with [datasheet] reader = "assistant": every datasheet read goes to the caller's assistant."""
        rules = self.rules()
        return dict(rules, datasheet=dict(rules.get("datasheet") or {}, reader="assistant"))

    def _assistant_reader(self, out, rules):
        """A datasheet Reader that hands every read to the calling assistant (ecadlib.ds_assistant) and never sends a
        datasheet to a model: forced so whatever the rules file or ECADLIB_DATASHEET_READER says (=api would otherwise
        make this a paid read), with no key, no batch and no billed web search."""
        from . import datasheet as D, ds_assistant as DA
        rd = D.Reader(out, self.root / "http_cache", None, rules,
                      CachedHTTP(self.root / "http_cache", offline=self.offline, timeout=60), batch=False,
                      log=lambda *a: None, handoff=False)
        rd.cfg.update(reader="assistant", web_search=False, web_search_package=False, web_search_pinout=False)
        rd.assistant, rd.key, rd.batch = DA.root(out), None, False
        return rd

    def assistant_reads(self, bom, progress=None):
        """The librarian run for a BOM with every datasheet read handed to the calling assistant (MCP): no key, no
        cost. Answers already saved (assistant_answer) are used, those parts built and the release check re-run; ->
        the run's counts and `waiting`, the reads still owed (ds_assistant.describe), each with its id."""
        from . import ds_assistant as DA, librarian as L
        bom_path = self._bom_path(bom)
        lines, _ = self._read_bom(bom_path)
        out = self._librarian_dir(bom_path)
        rules = self._assistant_rules()
        log, n = [], [0]

        def note(msg):
            log.append(str(msg).strip())
            n[0] += 1
            if progress:
                progress(min(n[0], len(lines)), len(lines), str(msg).strip()[:80])
        if progress:
            progress(0, len(lines), "looking up parts")
        rd = self._assistant_reader(out, rules)
        rd.say = note
        items = L.run(str(bom_path), self.libs + [str(self.root / "footprints")], out, None, None, False, [],
                      self.offline, self.root / "http_cache", 0.5, self._librarian_providers(), log=note, rules=rules,
                      reader=rd, generated=[str(self.root / "footprints")],
                      lookup=progress and (lambda i, total, label: progress(i, total, f"looking up {label}"[:80])))
        r = self._librarian_summary(bom_path, items, log)
        base = DA.root(out)
        wait = [DA.describe(base, base / w) for w in DA.waiting(base)]
        held = {i["name"]: i for i in items if i.get("status") == "held"}
        r.pop("review", None)                          # (library_parts / held_parts say it part by part)
        r.pop("log", None)
        r["held_parts"] = sorted(held)
        r["waiting"] = wait
        try:
            state = json.loads((out / "librarian_state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        late = DA.late(base, state)                    # (saved while this run went on: not used yet, not refused)
        bad = [x for x in DA.rejected(base, state) if x["part"] not in late]
        r["not_built"] = bad
        # a part with no datasheet link has no read to wait on (librarian: "no datasheet URL known"), so needs_pdf never
        # names it: say put_datasheet takes its PDF too (MCP test 2026-12-07)
        nolink = sorted(i["name"] for i in items if i.get("status") == "held" and any(
            str(t).startswith("datasheet: no datasheet URL known") for t in (i.get("librarian") or {}).get("tried") or ()))
        if nolink:
            r["no_datasheet"] = nolink
        r["next"] = ("Nothing waits for a datasheet read. Show the user what is ready and what is held (held_parts)."
                     if not wait else
                     f"{len(wait)} datasheet read(s) wait for you. For each: assistant_read with its id, read the pages, "
                     "assistant_answer with the JSON; then call assistant_reads again to build them."
                     + (" Some have no PDF yet (needs_pdf): give put_datasheet the PDF's address on the maker's own site "
                        "(url: ecadlib downloads it itself). Failing that, save the PDF where needs_pdf says or pass "
                        "content_base64; the part then waits for the user to check the PDF. Then call "
                        "assistant_reads again; or tell the user which PDFs to save." if any(
                            "needs_pdf" in w for w in wait) else ""))
        if late:
            r["next"] = ("" if not wait else r["next"] + " ") + (
                f"{len(late)} answer(s) were saved while this run went on and are not used yet ({', '.join(sorted(late)[:8])}"
                f"{', ...' if len(late) > 8 else ''}): call assistant_reads again to build them.")
        if bad:
            r["next"] += (f" {len(bad)} answered read(s) built no part or were not used (not_built says why, with the read's id): look at "
                          "the pages again with assistant_read; where the datasheet shows what is missing or wrong, fix "
                          "the answer and save it with assistant_answer and replace true, then call assistant_reads "
                          "again. Where the datasheet really does not show it, leave the part held and tell the user why.")
        if r.get("released_on_your_reads"):
            r["next"] += " Tell the user about released_on_your_reads."
        if nolink:
            r["next"] += (f" {len(nolink)} held part(s) have no datasheet link (no_datasheet: {', '.join(nolink[:8])}"
                          f"{', ...' if len(nolink) > 8 else ''}): if you find a part's datasheet, save it as "
                          "datasheet/assistant/pdfs/<part number>.pdf or pass it to put_datasheet (part, and url or "
                          "content_base64), then call assistant_reads again; otherwise tell the user which PDFs to find.")
        from .firstrun import reads_off
        if reads_off(rules, paid=False):               # nothing was handed over: not "nothing waits" (audit U4)
            r["next"] = (f"No datasheet was handed to you: {reads_off(rules, paid=False)}. Tell the user; change their "
                         "settings only when they ask you to.")
        return r

    def _assistant_base(self, bom, rid=None):
        """The BOM's request folders. A BOM path that is not a file is said as that: an agent that mistyped the path
        (MCP test 2026-12-01: sub-agents copied ".../-home-user/5..." as ".../-home-user-5...") was told no read was
        waiting, and concluded that agents working side by side broke each other."""
        from . import ds_assistant as DA
        p = self._bom_path(bom)
        try:
            found = p.is_file()
        except OSError:
            found = False
        if not found:
            hit = self._assistant_base_of(rid)        # round 2 (2026-12-01): sub-agents still mistyped the path; a read's
            if hit is not None:                       # id is unique in the workspace, so it alone finds the BOM's folder
                return hit
            raise ValueError(f"BOM not found: {str(bom)[:300]!r} is not a file. Pass the bom exactly as you passed it "
                             f"to assistant_reads (copy the path character by character){self._known_boms()}")
        return DA.root(self._librarian_dir(p))

    def _assistant_base_of(self, rid):
        """The one BOM's request folder that holds a read with this exact id, or None (no id, a path-like id, none or
        several have it). Only folders ecadlib made under <workspace>/librarian are looked at."""
        from . import ds_assistant as DA
        rid = str(rid or "").strip()
        if not rid or rid in (".", "..") or any(c in rid for c in "/\\:"):
            return None
        try:
            hits = [DA.root(d) for d in (self.root / "librarian").iterdir()
                    if d.is_dir() and (DA.root(d) / rid / "request.md").is_file()]
        except OSError:
            return None
        return hits[0] if len(hits) == 1 else None

    def assistant_read(self, bom, rid, pages=None, schema=True, page_text=True):
        """One read the calling assistant owes (ds_assistant.handout): its task, schema, pages. Changes nothing."""
        from . import ds_assistant as DA
        return DA.handout(self._assistant_base(bom, rid), rid, pages, schema=schema, text=page_text)

    def assistant_answer(self, bom, rid, answer, replace=False):
        """Check the calling assistant's answer against the read's schema and save it as that read's answer.json."""
        from . import ds_assistant as DA
        base = self._assistant_base(bom, rid)
        r = DA.save_answer(base, rid, answer, replace=replace)
        left = DA.waiting(base)
        r["waiting"] = len(left)
        r["next"] = (f"{len(left)} more read(s) wait; answer them too, then call assistant_reads to build the parts"
                     if left else "every read is answered: call assistant_reads to build the parts and see what is next")
        return r

    PUT_MAX = 24 * 2 ** 20                            # put_datasheet content: datasheet.MAX_PDF, the most a read sends

    def put_datasheet(self, bom, part=None, rid=None, url=None, content=None):
        """Save a part's datasheet where its read expects it (datasheet/assistant/pdfs/<MPN>.pdf) for an assistant that
        cannot write files (Claude Desktop, claude.ai): from url (ecadlib's own downloader, with its checks) or from
        content (the PDF's bytes). Refused, with nothing saved, unless it is a whole PDF that opens, has pages and does
        not name another part only; one with no text to tell by is saved with confirmed false and a note (its read's
        review keeps the part with a person). -> {"saved", "file", "part", "pages", "confirmed", "reads", "next"}."""
        from . import datasheet as D, ds_assistant as DA, ds_route as DR
        if not part and not rid:
            raise ValueError("put_datasheet needs part (the part number) or id (a read's id from assistant_reads)")
        if (url is None) == (content is None):
            raise ValueError("put_datasheet needs url (a link to the PDF) or content_base64 (the PDF itself), one of them")
        base = self._assistant_base(bom, rid)
        mpn = item = None
        if rid:
            try:
                job = json.loads((DA.find(base, rid, exact=True) / "job.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                job = {}
            mpn = job.get("part") if isinstance(job, dict) else None
            if not mpn:
                raise ValueError(f"the read {rid!r} names no part number: pass part instead")
            if part and D._mpn_key(part) not in (D._mpn_key(mpn), D._mpn_key(job.get("name"))):
                raise ValueError(f"the read {rid!r} is for {mpn}, not {part}: nothing saved")
        else:
            try:
                items = json.loads((base.parent.parent / "plan.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise ValueError("no librarian plan for this BOM yet: call assistant_reads first")
            items = items if isinstance(items, list) else items.get("items") or []
            have, line = {}, {}
            for it in items:
                if isinstance(it, dict) and it.get("name"):
                    own = D._plan_line(it)[1] or it["name"]
                    for k in (it["name"], own):
                        have.setdefault(D._mpn_key(k), own)
                        line.setdefault(D._mpn_key(k), it)
            mpn = have.get(D._mpn_key(part))
            item = line.get(D._mpn_key(part))
            if not mpn:
                raise ValueError(f"{str(part)[:80]!r} is not a part of this BOM's plan (nothing saved): pass its part "
                                 "number as assistant_reads or held_parts names it")
        got, asked = None, str(url or "").strip() or None    # the address ecadlib downloaded it from (ds_assistant.note_pdf)
        if url is not None:
            rd = self._assistant_reader(base.parent.parent, self._assistant_rules())   # (base: <out>/datasheet/assistant)
            try:
                data, prov = rd.store.fetch(str(url).strip(), "put_datasheet", handoff=False, mpn=mpn, public=True)
                got = prov.get("final_url") or prov.get("url") or str(url).strip()
            except D.DatasheetError as e:
                raise ValueError(f"the PDF was not downloaded, nothing saved: {e}. Download it yourself and pass "
                                 "content_base64, or tell the user which PDF to save")
        else:
            data = content
        if len(data) > self.PUT_MAX:
            raise ValueError(f"the PDF is {len(data) >> 20} MB, more than the {self.PUT_MAX >> 20} MB a read can use: "
                             "nothing saved")
        if not D.is_pdf(data):
            raise ValueError("that is not a PDF (it does not start with %PDF-: a web page or another file?): nothing saved")
        if not D.pdf_complete(data):
            raise ValueError(f"nothing saved: {D.cut_off(data)}")
        try:
            import io, pypdf
            D._quiet_pypdf()
            n = len(pypdf.PdfReader(io.BytesIO(data)).pages)
        except ImportError:
            n = D.pdf_pages(data)
        except Exception as e:
            if type(e).__name__ in ("FileNotDecryptedError", "DependencyError") or "decrypt" in str(e).lower():
                # a PDF that opens only with a password (MCP test 2026-12-20: "FileNotDecryptedError: File has not been
                # decrypted" said nothing a person could act on)
                raise ValueError("the PDF is password-protected (it opens only with a password), so ecadlib cannot "
                                 "read it: nothing saved. Pass the maker's own copy, or ask the user for one saved "
                                 "without the password")
            raise ValueError(f"the PDF does not open ({type(e).__name__}: {str(e)[:120]}): nothing saved")
        if not n:
            raise ValueError("the PDF opens but has no pages: nothing saved")
        from . import pdf_render as PR
        if PR.renderer():
            try:
                PR.render_png(data, 1, 30)
            except Exception:
                raise ValueError("the PDF's first page cannot be drawn (a damaged PDF): nothing saved")
        texts = DR.page_texts(data, D.MENTION_PAGES)
        other = D.not_a_datasheet((texts or [])[:1], D.NEVER_DATASHEET)
        said = D.mentions_part(texts, mpn)
        if said is False and n > D.MENTION_BIG:
            said = D.mentions_part(DR.page_texts(data, D.MENTION_DEEP), mpn)
        if other or said is False:
            raise ValueError(f"this PDF is not {mpn}'s datasheet ({other or f'its first pages do not mention {mpn}'}): "
                             "nothing saved")
        # said None: no text to tell by (a scanned datasheet, a text layer that does not read). Refusing would leave a
        # part whose only datasheet is a scan with no way in over MCP, so it is saved, said so here, and the read of it
        # carries a review line (Reader.job: "has no text to tell by ... (a scan?)") that keeps the part with a person
        # whatever the reads agree on (MCP test 2026-12-07: any image-only PDF was taken for any part, unsaid)
        unsure = None if said else (f"could not confirm this PDF is {mpn}'s datasheet: it has no text to read (a scan?). "
                                    f"It is saved and read, and {mpn}'s review says so: the part stays held until a "
                                    f"person checks the PDF is {mpn}'s. Look at its first page yourself; if it is "
                                    "another part's, put_datasheet the right PDF (it replaces this one)")
        f = DA.pdf_folder(base) / DA.pdf_name(mpn)
        f.parent.mkdir(parents=True, exist_ok=True)
        had = f.is_file()
        from .fsutil import write_bytes_atomic
        write_bytes_atomic(f, data)
        DA.note_pdf(base, mpn, data, got, asked)
        reads = [r["id"] for r in (DA.describe(base, base / w) for w in DA.waiting(base))
                 if "needs_pdf" in r and D._mpn_key(r.get("mpn")) == D._mpn_key(mpn)]
        r = {"saved": f"pdfs/{f.name}", "file": str(f.resolve()), "part": mpn, "pages": n, "replaced": had,
             "confirmed": not unsure, "reads": reads,
             "next": (f"call assistant_reads with this bom: {', '.join(reads)} (no pages) is then asked for again "
                      f"with this PDF's {n} page(s) under a new id; answer that one" if reads else
                      f"call assistant_reads with this bom: it reads {mpn} from this PDF and lists the read it needs")}
        if not reads and item is not None and not any(
                str(t).startswith("datasheet:") for t in (item.get("librarian") or {}).get("tried") or ()):
            # found without a datasheet (a KiCad or standard-package land, say): the librarian asks no read for it, so
            # none is ever listed and the next run does not use this PDF. Said, with what holds it, rather than a read
            # that never comes (MCP test 2026-12-15/16: MMPC0402-1R0MT, a 0402 chip inductor built from the BOM's
            # "0402", was told "it reads ... and lists the read it needs" and no read ever appeared)
            src = ((item.get("source") or {}).get("footprint") or "").strip()
            from . import messages as M
            why = [e["text"] for e in M.explain_all(item.get("hold_reasons") or [], item)]
            r["read"] = False
            r["next"] = (f"{mpn} was found without a datasheet read{f' (its footprint is {src})' if src else ''}, so "
                         "no read is asked for it and assistant_reads will not list one: the PDF is saved for the user "
                         "to compare with. "
                         + (f"It is held: {why[0]} " if item.get("status") == "held" and why else "")
                         + "Tell the user to compare the part's footprint with this datasheet on ecadlib's page; "
                         "releasing it is theirs")
        ask = DA.unvouched(base, f.name, data, None, DA.own_links([(job.get("url"), job.get("where"))]) if rid else [], mpn)
        if ask and not unsure:                         # (said now, while the assistant can still find the maker's link)
            r["note"] = (f"{ask}. The part is built from it, but waits for a person. " + (
                f"If it is not {mpn}'s datasheet, put_datasheet the right one (it replaces this one)"
                if "running header names" in ask else "If you have the PDF's address on the maker's own site, pass that as "
                "url instead: ecadlib then downloads it itself"))
        if unsure:
            r["note"] = unsure
            r["next"] = f"{unsure}. Then {r['next']}"
        return r

    def _offline_note(self, q):
        """--offline: a quote says the reads wait for a run without it (not that no key is stored)."""
        if q and self.offline:
            from . import datasheet as D
            q["text"] = q["text"].split(". No API key")[0].rstrip(".") + f". {D.OFFLINE}."
            q["offline"] = True
        return q

    def _approve_cost(self, q, approved_usd, over_limit_ok, price_unknown_ok, what=""):
        """ai_cost.approve for every paid step. Review 2026-11-23 (2.3): when the step was asked for over MCP, the
        approval is the person's, not the call's arguments: their grant of this quote (on the ecadlib page) or the cap
        they set themselves on their setup page (confirm.spend, own_cap); without either nothing starts (confirm.NeedsPerson)."""
        from . import ai_cost as AC, confirm as CF, llm as LL
        if LL.paid_off(self.rules()):                 # "No AI": nobody is asked to approve money that cannot be spent
            raise ValueError(LL.PAID_OFF)
        if CF.caller():
            approved_usd, over_limit_ok, price_unknown_ok = CF.spend(self.root, q, approved_usd, what)
        return AC.approve(q, approved_usd, over_limit_ok, price_unknown_ok)

    def ai_read(self, bom, approved_usd=None, over_limit_ok=False, price_unknown_ok=False, parts=None, progress=None):
        """Read the datasheets of ai_quote() after the person approved its cost: one synchronous request per part,
        held to approved_usd (the Reader's max_cost_usd), built, marked verify, release check re-run. The summary's
        "ai_cost" puts the real cost (the cost ledger) next to the estimate. Raises ValueError when the estimate is
        now higher than approved, over the limit without over_limit_ok, or the model has no known price without
        price_unknown_ok."""
        from . import ai_cost as AC, datasheet as D
        if self.offline:
            raise ValueError(D.OFFLINE)
        bom_path = self._bom_path(bom)
        out = self._librarian_dir(bom_path)
        q = self.ai_quote(bom, parts)
        if q is None:
            r = self._librarian_summary(bom_path, json.loads((out / "plan.json").read_text(encoding="utf-8")), [])
            return dict(r, ai=None, ai_cost=None)
        if not q["key_set"]:
            raise ValueError(q["text"])
        cap, yes = self._approve_cost(q, approved_usd, over_limit_ok, price_unknown_ok, out)
        rd = self._datasheet_reader(out, batch=False, yes=yes)
        rd.set_cap(cap)                               # never more than the person saw and approved: a cap they set
        log, n = [], [0]

        def note(msg):
            log.append(str(msg).strip())
            n[0] += 1
            if progress:
                progress(min(n[0], q["parts"]), q["parts"], str(msg).strip()[:80])
        rd.say = note
        if progress:
            progress(0, q["parts"], f"reading {q['parts']} datasheet(s) with {q['model']}")
        since = AC.mark(out)
        items = D.fill_plan(out / "plan.json", rd, self.rules(), log=note, parts=set(parts or []) or None)
        r = self._librarian_summary(bom_path, items, log)
        r["ai_cost"] = AC.after(q, AC.spent(out, since))
        return r

    def release_check(self, bom, allow=(), unallow=(), user=None, reason="", via="local page"):
        """Re-run the release check on the librarian's plan, optionally releasing named parts despite their
        failures (allow) or taking that back (unallow). user is recorded as the person who gave the allow
        (approvals' no_self_approval uses it): an allow needs it (refused without, as an approval is), never taken from
        this computer's identity, which on a shared computer is not who clicked. reason: why they release it; with
        who and when it goes into the library's ledger (release_check.record_allow), which is what makes the plan's
        allow block count. Never called with allow for an MCP client (mcp_server asks the person instead). Never
        touches the network.
        While another run holds the library lock (a librarian run, a publisher), the decision is recorded in
        plan.json at once under plan.lock only: that run keeps decisions recorded meanwhile (librarian DECISIONS,
        save_plan), and the release itself goes into the ledger when a writer next settles the library (the run's
        own baseline) -> the summary then says so in `pending`."""
        try:
            with self._plan_lock(bom):
                return self._release_check(bom, allow, unallow, user, reason=reason, via=via)
        except LibraryBusy:
            pass
        with self._decision_lock():
            out = self._release_check(bom, allow, unallow, user, record=False, reason=reason, via=via)
        out["pending"] = (f"recorded; another run is changing this library right now, so the release is recorded in "
                          f"the change ledger when it finishes")
        return out

    PLAN_LOCK_WAIT = 30                                # seconds a decision waits for plan.lock (held only briefly)

    @contextlib.contextmanager
    def _decision_lock(self):
        """plan.lock alone, for a decision (approve / reject, release anyway) that is only recorded into plan.json. It
        never needs the library lock, so it is never waited out by a librarian run: only by another short plan write."""
        from .fsutil import plan_lock
        with plan_lock(self.root, wait=True, timeout=self.PLAN_LOCK_WAIT) as free:
            if not free:
                raise ValueError("another ecadlib command is changing this plan right now; decide again in a minute")
            yield

    def _release_check(self, bom, allow=(), unallow=(), user=None, record=True, reason="", via="local page"):
        from . import release_check as RC
        user = user.strip() if isinstance(user, str) else ""
        if allow:                                          # as _approve_part: never this machine's git identity, which on a
            if not user:                                   # shared computer names someone else than who clicked
                raise ValueError("say who you are: type your name to release a part anyway (user is required, e.g. "
                                 "\"Ann Lee <ann@example.com>\"); it is recorded so that person cannot also approve it")
            if len(user) > 200 or any(c in user for c in "\r\n\0"):
                raise ValueError("user must be one line of at most 200 characters")
            reason = reason.strip() if isinstance(reason, str) else ""
            if not reason:                                 # security review 2026-11-23, 2.4: who, when and why
                raise ValueError("say why: a release anyway needs a reason (it is recorded with your name, so the "
                                 "person who signs the part off can see why it went out with its failures)")
            if len(reason) > 500 or "\0" in reason:
                raise ValueError("the reason must be at most 500 characters")
        bom_path = self._bom_path(bom)
        out = self._librarian_dir(bom_path)
        plan_f = out / "plan.json"
        if not plan_f.exists():
            raise self._no_plan(bom)
        items = json.loads(plan_f.read_text(encoding="utf-8"))
        unknown = set(allow) | set(unallow)
        unknown -= {i["name"] for i in items}
        if unknown:
            raise ValueError(f"not parts of this plan: {', '.join(sorted(unknown))}")
        rows = RC.apply(items, out, list(allow), list(unallow), who="ecadlib ui/mcp", rules=self.rules())
        if allow:                                          # the person who released it, so no_self_approval can see them
            from .approvals import post_check, stamp_allow
            stamp_allow(items, list(allow), user)
            RC.record_allow(items, out, list(allow), user, reason, via=via)   # who / when / why in the ledger: the
            post_check(items, out, rows)                                      # proof the allow block needs (2026-11-23)
        if unallow:
            RC.record_unallow(out, list(unallow), user, via=via)
        if allow and record:                               # change control: revision 1 of what was released
            RC.record_releases(items, out, list(allow), user)
        write_text_atomic(plan_f, json.dumps(items, indent=2))
        if allow or unallow:
            from . import timing
            timing.mark_review(out, "allow")
        RC.write_report(rows, out / "release_check", plan_f)
        from . import librarian as L
        L.write_review(L.review_rows(items), out, str(bom_path))
        return self._librarian_summary(bom_path, items, [])

    LIBRARY_LOCK_WAIT = 2                              # seconds a UI request waits for a library another run is changing
                                                       # (then: a decision is recorded at once, a file rewrite is queued)

    @contextlib.contextmanager
    def _plan_lock(self, bom=None, folder=None):
        """<workspace>/plan.lock around a plan rewrite (locked methods call the unlocked _bodies): while another ecadlib
        command rewrites the plan, a change written now would be overwritten by its copy, so it is refused instead.
        bom / folder: the rewrite goes on to change-control steps (release anyway, resolve, dedupe merge, restyle, part
        approve), so that plan's library lock is taken first (the lock order in fsutil); a run holding it (a librarian
        run, a publisher) raises LibraryBusy after a few seconds instead of a wait with plan.lock held: the caller
        records a decision without it (release_check) or the web UI queues the request until the lock is free."""
        from .fsutil import plan_lock
        if folder is None and bom is not None:
            folder = self._librarian_dir(self._bom_path(bom))
        with self._library_lock(folder):
            with plan_lock(self.root, wait=True, timeout=self.PLAN_LOCK_WAIT) as free:
                if not free:
                    raise ValueError("another ecadlib command is changing this plan right now; try again in a minute")
                yield

    @contextlib.contextmanager
    def _library_lock(self, folder):
        from . import ledger as LG
        if folder is None or not (Path(folder) / "plan.json").is_file():
            yield
            return
        try:
            key = LG.lock(folder, wait=self.LIBRARY_LOCK_WAIT)
        except LG.LedgerError:
            raise LibraryBusy("another ecadlib command is changing this library right now; try again in a minute",
                              folder) from None
        try:
            yield
        finally:
            LG.unlock(key)

    @staticmethod
    def _own_reads(items, most=20):
        """{"released_on_your_reads": {count, parts, say}}: ready parts only the assistant's own two reads confirmed
        (librarian.AGREEING_FLAG) and no person has signed off or released; {} when there are none."""
        from .librarian import AGREEING_FLAG
        names = [i["name"] for i in items if i["status"] == "ready" and not i.get("allow")
                 and not (i.get("approval") or {}).get("approved_by")
                 and any(AGREEING_FLAG in str(x) for x in (i.get("librarian") or {}).get("review") or ())]
        return {"released_on_your_reads": {"count": len(names), "parts": names[:most], "say":
                "ready, but only the assistant's own two reads of the datasheet confirm them and no person has looked: "
                "tell the user, so they can compare them with the datasheet"}} if names else {}

    def _librarian_summary(self, bom_path, items, log):
        from . import librarian as L, reports as RP
        out = self._librarian_dir(bom_path)
        rows = L.review_rows(items)
        for r, it in zip(rows, items):
            r["allowed"] = bool(it.get("allow"))
            a = it.get("approval")
            r["approval"] = {k: a.get(k) for k in ("required", "met", "approved_by", "missing", "stale")} if a else None
            if it.get("duplicate_of"):
                r["duplicate_of"] = it["duplicate_of"]
            v = RP.part_view(it)                    # the shared voice: status word, reasons and checks with a next step
            r["word"] = v["word"]
            r["says"] = [{k: e[k] for k in ("code", "text", "fix", "note")} for e in v["reasons"] + v["checks"]]
        files = [out / f for f in ("review.md", "review.html", "release_check.md", "plan.json", "dedupe.md")]
        return {"bom": self.rel(bom_path) if self._is_inside(bom_path) else str(bom_path),
                "parts": len(items), "ready": sum(i["status"] == "ready" for i in items),
                "held": sum(i["status"] == "held" for i in items),
                "awaiting_approval": sum(i["status"] == "awaiting_approval" for i in items),
                "duplicates": sum(i["status"] == "duplicate" for i in items),
                # held or waiting for a sign-off, so the counts add up; a ready part's note is for a look when there is time
                "needs_person": sum(i["status"] in ("held", "awaiting_approval") for i in items),
                "ready_with_notes": sum(i["status"] == "ready" and bool(r["needs_human"]) for i, r in zip(items, rows)),
                **self._own_reads(items), "review": rows,
                "reports": [self.rel(f) for f in files if f.exists()], "log": log[-60:]}

    # ------------------------------------------------------------------ held parts (ecadlib.resolve)
    def _plan(self, bom):
        """(bom_path, plan.json path, items) of the librarian plan for a BOM; the plan is always inside the workspace."""
        bom_path = self._bom_path(bom)
        plan_f = self.inside(self.rel(self._librarian_dir(bom_path) / "plan.json"))
        if not plan_f.exists():
            raise self._no_plan(bom)
        items = json.loads(plan_f.read_text(encoding="utf-8"))
        if isinstance(items, list):                # a part on a status only a removed feature wrote: held
            from .kicad_export import held_if_old
            for it in items:
                if isinstance(it, dict):
                    held_if_old(it)
        return bom_path, plan_f, items

    @staticmethod
    def _part(items, part):
        if not isinstance(part, str) or not part.strip():
            raise ValueError("no part given")
        it = next((i for i in items if i["name"] == part), None)
        if it is None:
            raise ValueError(f"{part!r} is not a part of this plan")
        return it

    def _resolve_sources(self):
        from . import resolve as R
        return R.Sources(self.root / "http_cache", self.libs + [str(self.root / "footprints")], self.offline)

    @staticmethod
    def _kind(kind):
        from . import resolve as R
        if kind not in R.KINDS:
            raise ValueError(f"kind must be one of {', '.join(R.KINDS)}")
        return kind

    def _bom_label(self, bom_path):
        return self.rel(bom_path) if self._is_inside(bom_path) else str(bom_path)

    def held_parts(self, bom):
        """Held plan items: name, folder, missing halves, hold reasons and where each half came from. No network."""
        from . import resolve as R
        bom_path, plan_f, items = self._plan(bom)
        from . import messages as M            # each reason also as a plain sentence + next step (code kept)
        held, by = R.held(plan_f), {i["name"]: i for i in items}
        held = [dict(h, reasons=[{k: e[k] for k in ("code", "text", "fix", "note")}
                                 for e in M.explain_all(h["hold_reasons"], by.get(h["name"]))]) for h in held]
        return {"bom": self._bom_label(bom_path), "plan": self.rel(plan_f), "held": held}

    def part_candidates(self, bom, part, kind=None, limit=10, progress=None):
        """Ranked symbol / footprint candidates for one plan item (default: its missing halves, else both), with the
        item's current state. May fetch KiCad library files (through the HTTP cache; offline uses the cache only)."""
        from . import resolve as R
        _, plan_f, items = self._plan(bom)
        it = self._part(items, part)
        kinds = [self._kind(kind)] if kind else (R.missing(it) or list(R.KINDS))
        try:
            limit = max(1, min(50, int(limit or 10)))
        except (TypeError, ValueError):
            raise ValueError("limit must be a number") from None
        src, out = self._resolve_sources(), {}
        for n, k in enumerate(kinds):
            if progress:
                progress(n, len(kinds), f"{k} candidates for {part}")
            out[k] = R.candidates(it, k, plan_f.parent, src, limit)
        if progress:
            progress(len(kinds), len(kinds), "done")
        return {"part": part, "item": R.show(plan_f, part), "candidates": out,
                "no_candidate": {k: R.no_candidate(it, k) for k, cs in out.items() if not cs}}

    _CID = re.compile(r"(kicad|local):[^:/\\\0]+:[^:/\\\0]+|spec:[^:/\\\0]+")

    def choose_part(self, bom, part, kind, candidate_id, pin_map=None, user=None, approve=True):
        """Use a candidate (kicad:Lib:Name, local:Lib:Name or spec:Name) for one half of a plan item, convert it into
        the librarian's models folder, then re-run the release check and rewrite the review / release-check reports.
        pin_map {symbol pin: pad} remaps pin numbers. Returns the librarian summary plus `chosen`. approve=False: the
        choice is not an approval of a change to a released part (resolve.choose), which is then held."""
        with self._plan_lock(bom):
            return self._choose_part(bom, part, kind, candidate_id, pin_map, user, approve)

    def _choose_part(self, bom, part, kind, candidate_id, pin_map=None, user=None, approve=True):
        from . import resolve as R
        _, plan_f, items = self._plan(bom)
        self._part(items, part)
        self._kind(kind)
        if not isinstance(candidate_id, str) or not self._CID.fullmatch(candidate_id) or \
                any(s.strip() in ("", ".", "..") for s in candidate_id.split(":")):
            raise ValueError(f"candidate id {candidate_id!r} must look like kicad:Lib:Name, local:Lib:Name or spec:Name")
        if pin_map is not None and not (isinstance(pin_map, dict) and all(
                isinstance(a, str) and isinstance(b, str) and a and b and len(a) < 40 and len(b) < 40 for a, b in pin_map.items())):
            raise ValueError("pin_map must map symbol pin numbers to pad numbers, e.g. {\"S1\": \"SH\"}")
        try:
            chosen = R.choose(plan_f, part, kind, candidate_id, src=self._resolve_sources(), pin_map=pin_map or None,
                              user=user, approve=approve)
        except FileNotFoundError as e:
            raise ValueError(str(e)) from e
        out = self._release_check(bom)    # the whole plan again (lock already held): reports, statuses, approvals
        out["chosen"] = chosen
        return out

    # ------------------------------------------------------------------ sign-off (ecadlib.approvals)
    def approval_status(self, bom):
        """The sign-off policy next to the plan (none = approvals are recorded, not enforced) and one row per part."""
        from . import approvals as AP
        bom_path, plan_f, items = self._plan(bom)
        base = plan_f.parent
        policy = AP.load_policy(base)
        pf, audit = AP.policy_file(base), base / AP.AUDIT
        return {"bom": self._bom_label(bom_path), "policy": policy, "policy_file": self.rel(pf) if pf else None,
                "rows": AP.status_rows(items, policy, base),
                "awaiting_approval": sum(i.get("status") == "awaiting_approval" for i in items),
                "audit": self.rel(audit) if audit.exists() else None}

    def approve_part(self, bom, part, decision, user, role=None, comment="", via="ecadlib ui/mcp", aliases=()):
        """Record an approve / reject (see _approve_part). Holds <workspace>/plan.lock while it rewrites the plan: while
        another ecadlib command rewrites it, the decision is refused ("decide again in a minute") instead of being
        overwritten when that command saves its copy. plan.lock is held only for short plan writes (a librarian run
        holds it for its final write, not while it looks parts up, and keeps decisions recorded meanwhile): the
        decision waits for it a few seconds rather than being refused."""
        with self._decision_lock():
            return self._approve_part(bom, part, decision, user, role, comment, via)

    def _approve_part(self, bom, part, decision, user, role=None, comment="", via="ecadlib ui/mcp"):
        """Record an approve / reject for one part as `user`. user is required: locally there is no login, so the
        caller says who it is (never taken from this machine's git identity). Every decision, refused ones included, is
        appended to approvals_audit.jsonl; the part then flips between ready and awaiting_approval."""
        from . import approvals as AP, librarian as L
        if decision not in ("approve", "reject"):
            raise ValueError("decision must be approve or reject")
        user = user.strip() if isinstance(user, str) else ""
        if not user:
            raise ValueError("say who you are: user is required (e.g. \"Ann Lee <ann@example.com>\")")
        if len(user) > 200 or any(c in user for c in "\r\n\0"):
            raise ValueError("user must be one line of at most 200 characters")
        role = (role.strip() if isinstance(role, str) else "") or None
        comment = comment if isinstance(comment, str) else ""
        bom_path, plan_f, items = self._plan(bom)
        it, base = self._part(items, part), plan_f.parent
        policy = AP.load_policy(base)
        entry = {"ts": AP.now(), "plan": str(plan_f), "part": part, "who": user, "role": role or "", "decision": decision,
                 "comment": comment, "via": via, **AP.part_id(it)}
        try:
            rec = AP.decide(it, decision, user, role, comment, base, policy)
        except AP.Refused as e:
            entry["result"] = f"refused: {e}"
            AP.audit(base, entry)
            raise ValueError(str(e)) from e
        status = AP.refresh_status(it, policy, base)
        entry.update(role=rec["role"], hash=rec["hash"], result="recorded", status=status)
        AP.audit(base, entry)
        write_text_atomic(plan_f, json.dumps(items, indent=2))
        from . import timing                   # review time: from the release check to this decision
        timing.mark_review(base, decision)
        L.write_review(L.review_rows(items), base, str(bom_path))
        out = self._librarian_summary(bom_path, items, [])
        out["decision"] = {"part": part, "decision": decision, "who": user, "role": rec["role"], "status": status,
                           "enforced": bool(policy)}
        return out

    # ------------------------------------------------------------------ duplicates (ecadlib.dedupe)
    def find_duplicates(self, bom, merge=False):
        """Duplicate parts (same MPN), footprints (same geometry) and symbols (same pinout) across the librarian plan
        and the workspace's altium_models/ and footprints/. merge=True points duplicates at their keeper in the plan
        (library files are never changed; plan.json.pre-dedupe keeps the old plan) and re-runs the release check."""
        with self._plan_lock(bom) if merge else contextlib.nullcontext():
            return self._find_duplicates(bom, merge)

    def _find_duplicates(self, bom, merge=False):
        from . import dedupe as D
        _, plan_f, _ = self._plan(bom)
        libs = [p for p in (self.models, self.root / "footprints") if p.exists()]
        r = D.run(plan_f, libs, do_merge=bool(merge), who="ecadlib ui/mcp", keep_held=True)
        keep = ("name", "origin", "mpn", "used_by", "status", "where", "files", "file")
        short = lambda f: self.rel(f) if self._is_inside(f) else str(f)
        groups = []
        for g in r["groups"]:
            members = []
            for m in g["members"]:
                m = {k: m[k] for k in keep if m.get(k) not in (None, "", [])}
                if "files" in m:
                    m["files"] = [short(f) for f in m["files"]]
                    m.pop("file", None)
                elif "file" in m:
                    m["file"] = short(m["file"])
                members.append(m)
            groups.append({"kind": g["kind"], "key": g["key"], "keeper": g["keeper"], "members": members})
        out = {"groups": groups, "mapping": r["mapping"], "errors": r["errors"], "merged": bool(merge),
               "reports": [self.rel(r["report"]), self.rel(r["map"])]}
        if merge:
            out["summary"] = self._release_check(bom)          # the plan lock is already held
        return out

    # ------------------------------------------------------------------ upkeep (ecadlib.upkeep)
    def upkeep_run(self, bom, checks=None, apply=False, workspace=None):
        """The weekly upkeep checks for a BOM (its librarian plan when there is one): lifecycle, KiCad upstream, price
        and stock, Altium 365 drift. Reports only what changed since the last upkeep run of this BOM; checks without
        credentials are skipped. apply=True reconverts KiCad parts whose sources changed. Never touches GitHub."""
        from . import upkeep as UK
        bom_path = self._bom_path(bom)
        base = self.root / "upkeep" / self._key(bom_path)
        plan_f = self._librarian_dir(bom_path) / "plan.json"
        src = plan_f if plan_f.exists() else bom_path
        manifest = next((m for m in (plan_f.parent / "models" / "manifest.json", self.models / "manifest.json")
                         if m.is_file()), None)
        rules = self.rules()
        rep = UK.run(str(src), checks or None, base / "state", base / "upkeep", manifest and str(manifest),
                     str(bom_path) if src != bom_path else None, workspace or None, bool(apply), rules,
                     UK.Ctx(cache=self.root / "http_cache", offline=self.offline))
        rel = lambda p: self.rel(p) if self._is_inside(p) else str(p)
        return {"bom": self._bom_label(bom_path), "input": rel(src), "new_changes": rep["new_changes"],
                "exit_code": rep["exit_code"],
                "checks": [{k: s[k] for k in ("check", "status", "reason", "changes", "resolved", "notes")} for s in rep["checks"]],
                "applied": [rel(p) for p in rep["applied_paths"]],
                "reports": [self.rel(base / "upkeep.md"), self.rel(base / "upkeep.json")]}
    # ------------------------------------------------------------------ Altium projects (ecadlib.altium_project)
    def project_bom(self, project, variant=None):
        """BOM straight from an Altium .PrjPcb / .SchDoc (with variants and ActiveBOM choices); writes
        reports/project_<name>.csv, which triage/librarian also accept, as does the project file itself."""
        from . import altium_project as AP
        p = self._bom_path(project)
        prj = AP.load_project(p, self.rules(), self._fence(p))   # house parameter names ([parameters] names)
        groups = AP.bom_groups(prj, variant)
        variants = [v["name"] for v in prj["variants"]]
        out = AP.write_bom_csv(groups, self.root / "reports" / f"project_{self._key(p)}{'_' + self.safe_name(variant) if variant else ''}.csv", variants)
        from . import ds_assistant as DA
        DA.mark_bom(out, DA.assistant_bom(p, self.root))                # a project the assistant uploaded: so are its BOM's links
        keep = ("designator", "qty", "mpn", "manufacturer", "value", "footprint", "description", "libref", "design_item_id",
                "dnp", "alternates", "variant_notes", "variants", "lifecycle", "item_guid", "revision_guid")
        return {"project": prj["name"], "variant": variant, "variants": variants, "sheets": [Path(s).name for s in prj["sheets"]],
                "components": len(prj["components"]), "lines": [{k: g[k] for k in keep} for g in groups],
                "warnings": prj["warnings"], "csv": self.rel(out)}

    def where_used(self, projects, part=None, plan=None):
        """Which projects use which part. projects: folders or project files. The library compared against is the
        given librarian plan (or every librarian plan in the workspace) plus altium_models/."""
        from . import altium_project as AP
        dirs = [self._bom_path(d) for d in ([projects] if isinstance(projects, str) else projects)]
        plans = [self._bom_path(plan)] if plan else sorted((self.root / "librarian").glob("*/plan.json"))
        if plan and not plans[0].is_file():
            raise ValueError(f"plan not found: {plan} is not a plan.json file")
        libs = [str(self.models)] if self.models.exists() else []
        res = AP.where_used(dirs, part, plans[0] if plans else None, libs, rules=self.rules(), root=self.root)
        files = AP.write_where_used(res, self.root / "reports" / "where_used")
        rows = AP.where_used_rows(res)
        return {"projects": res["projects"], "flags": res["flags"], "rows": rows, "warnings": res["warnings"],
                "library": [self.rel(p) if self._is_inside(p) else str(p) for p in plans[:1]] + [self.rel(l) for l in libs],
                "reports": [self.rel(f) for f in files.values()]}
    def _datasheet_reader(self, out, batch=True, wait=False, estimate=False, yes=False, offline=None):
        from . import datasheet as D
        rd = D.Reader(out, self.root / "http_cache", rules=self.rules(), batch=batch, wait=wait, estimate=estimate, yes=yes,
                      http=CachedHTTP(self.root / "http_cache", offline=self.offline if offline is None else offline,
                                      timeout=60), log=lambda *a: None,
                      handoff=False)          # the web UI, MCP and the menus: no terminal to tell what to save where
        rd.count_tokens = False     # quotes send nothing before the click: rough; the send-time cap check counts the same way
        return rd

    def datasheet_quote(self, bom, sync=False, parts=None):
        """datasheet_batch's cost as an ecadlib.ai_cost quote (batch price, or sync=True one request per part),
        sending nothing. None when no part needs a read."""
        from . import ai_cost as AC, datasheet as D
        out = self._librarian_dir(self._bom_path(bom))
        plan_f = out / "plan.json"
        if not plan_f.exists():
            raise self._no_plan(bom)
        rd = self._datasheet_reader(out, batch=not sync, estimate=True)
        return AC.quote(D.estimate_plan(plan_f, rd, set(parts or []) or None), self.rules(), key_set=bool(rd.key))

    def datasheet_batch(self, bom, sync=False, wait=False, parts=None, yes=False, approved_usd=None, over_limit_ok=False,
                        price_unknown_ok=False):
        """Read the datasheet of every part of the librarian plan that still has no symbol or footprint, as one
        Message Batch (sync=True: one Messages call per part), build them, mark them `verify` and re-run the release
        check. wait=False submits and returns; call again to collect (the batch id is kept, nothing is paid twice).
        Costs money, so like ai_read it needs approved_usd, the amount the person approved of datasheet_quote()
        (datasheet_estimate's "ai"); the reads are held to it. Needs the librarian's plan first."""
        from . import datasheet as D
        if self.offline:
            raise ValueError(D.OFFLINE)
        bom_path = self._bom_path(bom)
        out = self._librarian_dir(bom_path)
        rd = self._datasheet_reader(out, batch=not sync, wait=wait, yes=yes)
        if not rd.key and rd.ep["paid_off"]:
            from .llm import PAID_OFF
            raise ValueError(PAID_OFF)
        if not rd.key:
            raise ValueError(f"{D.settings(self.rules())['api_key_env']} is not set: the datasheet reader needs a Claude API key "
                             "(datasheet_estimate works without one)")
        if not (out / "plan.json").exists():
            raise self._no_plan(bom, "run the librarian (librarian_run) first, then datasheet_estimate for the cost")
        q = self.datasheet_quote(bom, sync, parts)
        if q is not None:                             # None: nothing left to buy (a submitted batch is only collected)
            cap, unknown_ok = self._approve_cost(q, approved_usd, over_limit_ok, price_unknown_ok, out)
            rd.yes = rd.yes or unknown_ok
            rd.set_cap(cap)                           # never more than the person saw and approved: a cap they set
        log = []
        rd.say = lambda m: log.append(str(m).strip())
        items = D.fill_plan(out / "plan.json", rd, self.rules(), log=log.append, parts=set(parts or []) or None)
        state = rd._state()
        r = self._librarian_summary(bom_path, items, log)
        r["batches"] = [{k: b.get(k) for k in ("id", "status", "counts", "collected", "errors")} for b in state["batches"]][-5:]
        r["pending"] = sum(1 for b in state["batches"] if not b.get("collected"))
        return r

    def datasheet_estimate(self, bom):
        """Tokens and cost of reading the datasheets the librarian plan still needs, before anything is sent (exact
        input counts with an API key, rough without). Downloads the datasheets (cached) to count their pages."""
        from . import datasheet as D
        bom_path = self._bom_path(bom)
        out = self._librarian_dir(bom_path)
        plan_f = out / "plan.json"
        if not plan_f.exists():
            raise self._no_plan(bom)
        rd = self._datasheet_reader(out, estimate=True)
        est = D.estimate_plan(plan_f, rd)
        from . import ai_cost as AC                   # datasheet_batch's approved_usd is this quote's approve_usd
        return dict(est, key_set=bool(rd.key), ai=AC.quote(est, self.rules(), key_set=bool(rd.key)))   # not exact_input:
        # an OpenAI key is set but never counts tokens

    def cross_checks(self, bom):
        """Which datasheet parts of the librarian plan were cross-checked against a second source (ecadlib.crosscheck)
        and how: agreed, disagreed (held, both values in the review), unchecked or skipped. Sends nothing."""
        import json
        from . import crosscheck as CC, partview as PV
        out = self._librarian_dir(self._bom_path(bom))
        plan_f = out / "plan.json"
        if not plan_f.exists():
            raise self._no_plan(bom)
        parts = []
        for it in json.loads(plan_f.read_text(encoding="utf-8")):
            if not it.get("cross_check"):
                continue
            shown = PV.cross_check(it["cross_check"]) or {}         # (the part panel's label and pins, R-FX18-5)
            parts.append({"part": it["name"], "status": it.get("status"), "cross_check": it["cross_check"]["status"],
                          "label": shown.get("label", ""), "summary": it["cross_check"].get("summary", ""),
                          **({"pins": shown["pins"]} if shown.get("pins") else {})})
        counts = {s: sum(p["cross_check"] == s for p in parts) for s in ("agreed", "disagreed", "unchecked", "skipped")}
        counts["pins_unchecked"] = sum(p.get("pins") == "unchecked" for p in parts)   # (of those agreed: pin names
        return {"parts": parts, "counts": counts, "modes": list(CC.MODES)}             # no second source compared)

    def library_parts(self, bom, pictures=True):
        """The librarian plan of a BOM as cards (ecadlib.partview): status in plain words, held reasons with a next
        step, cross-check and KiCad/Altium results with both values, datasheet link, cost and model, a footprint
        picture. Read-only, no network."""
        from . import partview as PV
        bom_path, plan_f, items = self._plan(bom)
        reports = [self.rel(f) for f in (plan_f.parent / n for n in ("review.md", "release_check.md", "plan.json")) if f.exists()]
        return dict(PV.cards(plan_f.parent, items, pictures), bom=self._bom_label(bom_path), plan=self.rel(plan_f), reports=reports)

    # ------------------------------------------------------------------ change control (ecadlib.change_gate, #105)
    def part_history(self, bom, part):
        """One part's ledger: released revisions, holds, approvals, rejects, publishes (newest first), and its held
        change if one waits. Read-only."""
        from . import change_gate as CG, ledger as LG
        _, plan_f, items = self._plan(bom)
        it = self._part(items, part)
        lg = LG.Ledger(plan_f.parent)
        head = lg.head(part)
        rows = []
        for e in lg.history(part):
            rows.append({k: e.get(k) for k in ("event", "revision", "base", "at", "writer", "by", "decision", "reason", "target",
                                                 "classes", "approved_by") if e.get(k) not in (None, "", [], {})})
            if e.get("changes") and e.get("event") in LG.RELEASES:
                rows[-1]["changes"] = [{"class": c["class"], "text": c["text"]} for c in e["changes"]][:200]
        change = it.get("change") if (it.get("change") or {}).get("state") == "held" else None
        if change and lg.proposal(part):       # the digest of the held change as it is now (what an approval names)
            change = dict(change, digest=CG.review_digest(lg, part))
        return {"part": part, "revision": head and head["revision"], "change": change, "history": rows[::-1],
                "policy": {k: v for k, v in CG.policy(None, plan_f.parent).items()}}

    def decide_change(self, bom, part, decision, user, comment="", role=None, digest=None):
        """Approve or reject a held change to a released part, from the web UI or MCP (the same as `ecadlib part
        approve / reject`). An approval names the digest of the held change the person was shown (the part card's
        change.digest); a change proposed again since is refused. Holds the plan lock like approve_part."""
        from . import change_cli as CC, change_gate as CG
        if decision not in ("approve", "reject"):
            raise ValueError("decision must be approve or reject")
        if decision == "approve" and not str(digest or "").strip():
            raise ValueError("digest is required: the digest of the held change shown to you (reload the part to see it)")
        _, plan_f, items = self._plan(bom)
        self._part(items, part)
        with self._plan_lock(folder=plan_f.parent):    # the library lock, then plan.lock (CC writes under both)
            try:
                res = (CC.approve(plan_f, [part], user, comment or "", role, {part: str(digest)}) if decision == "approve"
                       else CC.reject(plan_f, [part], user, comment or ""))
            except CG.ChangeError as e:
                raise ValueError(str(e)) from None
        return {"part": part, "decision": decision, "results": res}

    def revert_part(self, bom, part, revision, user, comment=""):
        """Release an older revision of a part again, as a new revision (`ecadlib part revert PART@REV`)."""
        from . import change_cli as CC, change_gate as CG
        try:
            revision = int(revision)
        except (TypeError, ValueError):
            raise ValueError("revision must be a number") from None
        _, plan_f, items = self._plan(bom)
        self._part(items, part)
        with self._plan_lock(folder=plan_f.parent):
            try:
                res = CC.revert(plan_f, f"{part}@{revision}", user, comment or "")
            except CG.ChangeError as e:
                raise ValueError(str(e)) from None
        return {"part": part, "results": res}

    def demo_bom(self):
        """Copy the bundled sample BOM (the one `ecadlib demo` uses) into uploads/demo/; -> its workspace path."""
        import shutil
        from .firstrun import DEMO_BOM
        if self.root.resolve() == Path(self.root.resolve().anchor):
            raise ValueError("the workspace is the filesystem root; start ecadlib ui with --workspace FOLDER")
        dest = self.root / "uploads" / "demo" / DEMO_BOM.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or dest.read_bytes() != DEMO_BOM.read_bytes():
            shutil.copyfile(DEMO_BOM, dest)
        return self.rel(dest)

    def altium365_workspaces(self):
        """The workspaces the token sees, each marked `configured` when it is the one the rules name ([altium365]
        workspace): the only one a real push goes to. `configured` at the top: that URL, or "" when none is set."""
        from . import altium365 as A
        conf = str((self.rules().get("altium365") or {}).get("workspace") or "").strip()
        got = [dict(w, configured=bool(conf) and A.ws_target(w.get("url")) == A.ws_target(conf))
               for w in A.Nexar(_nexar_token()).workspaces()]
        return {"workspaces": got, "configured": conf, "rules": self._label(self.rules_in_use() or self.rules_file())}

    def altium365_push(self, bom, workspace_url, dry_run=True, agreed=None):
        """Release ready parts and update parameters of existing ones; parts the release check held are left
        alone. dry_run (the default) sends nothing and returns the requests that would be made. A real push goes only
        to the workspace the rules name ([altium365] workspace), as the CLI and the menu do; no URL means that one.
        agreed: what the person said yes to over MCP (altium365_question): only those parts are touched, and nothing
        is sent when the parts, files, settings or workspace are no longer the ones they saw."""
        import contextlib
        from . import change_gate as CG
        plan = self._checked_plan(self._bom_path(bom), "nothing pushed to Altium 365", "push")
        # a real push of a librarian library holds the library lock from the settle step to the record (change control)
        with contextlib.nullcontext() if dry_run else CG.publishing(plan.parent):
            rules = self.rules()               # read once: settings saved during the push do not change it halfway
            url = self._a365_push_target(workspace_url, dry_run, rules)
            return self._altium365_push(bom, url, dry_run, plan, rules, agreed)

    def altium365_question(self, bom, workspace_url):
        """What a real push would do now, for the person to agree to (confirm.ask_push): the push itself, rehearsed
        (altium365.push's rehearse: it reads the workspace and sends nothing). What cannot run raises here. A hand edit
        since the last writer is settled first, as every export does. -> {"workspace", "parts": [{"name", "action"}],
        "left_out": [{"name", "why"}], "there": [names already up to date there], "transition", "digest"}; the digest
        covers the requests and the model files."""
        from . import altium365 as A, change_gate as CG, confirm as CF
        lib_plan = self._checked_plan(self._bom_path(bom), "nothing pushed to Altium 365", "push")
        with CG.publishing(lib_plan.parent):
            rules = self.rules()
            url = self._a365_push_target(workspace_url, False, rules)
            client = A.Nexar(_nexar_token())
            CG.publish_guard(lib_plan, json.loads(lib_plan.read_text(encoding="utf-8")), "altium365", rules=rules)
            items, policy = self._a365_items(bom, rules)
            odd = [i["name"] for i in items if not CF.askable(i["name"])]
            rows, digest, _ = self._a365_rehearse(client, [i for i in items if i["name"] not in odd], url, rules, policy,
                                                  lib_plan.parent)
        sent = ("release", "new_revision", "update_parameters")
        return {"workspace": url, "parts": [{"name": r["name"], "action": r["action"]} for r in rows if r["action"] in sent],
                "left_out": [{"name": r["name"], "why": "already there and up to date" if r["action"] == "up_to_date" else
                              "; ".join(filter(None, (str(r.get("detail") or r["action"]), r.get("still_there"))))}
                             for r in rows if r["action"] not in sent] +
                            [{"name": n, "why": "its name holds a hidden character or is too long to show: correct it in the BOM"}
                             for n in odd],
                "there": [r["name"] for r in rows if r["action"] == "up_to_date"],
                "transition": next((str(r["detail"]["transition"]) for r in rows if r["action"] == "new_revision"
                                    and r["detail"].get("transition")), ""), "digest": digest}

    def _a365_items(self, bom, rules):
        """(items, sign-off policy as it is now, not as at the last check) of a push."""
        from .approvals import load_policy
        plan = self.altium365_plan(bom)
        return plan["items"], load_policy(self.inside(plan["plan"]).parent)

    def _a365_rehearse(self, client, items, url, rules, policy, folder):
        """A push of items with nothing sent -> (its results, a hash of the requests it would send and the model files
        of the parts it sends, {file: sha256})."""
        import hashlib
        from . import altium365 as A
        sends = []
        rows = A.push(items, client, url, policy=policy, rules=rules, folder=folder, rehearse=sends)
        names = {r["name"] for r in rows if r["action"] in ("release", "new_revision", "update_parameters")}
        files = {str((i.get(k) or {}).get("file") or "") for i in items if i["name"] in names for k in ("symbol", "footprint")}
        shas = {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).is_file() else None for f in files - {""}}
        return rows, hashlib.sha256(json.dumps([url, sends, shas], sort_keys=True, default=str).encode("utf-8")).hexdigest(), shas

    def _a365_push_target(self, workspace_url, dry_run, rules=None):
        """The workspace URL a push goes to. A real push (it creates components) is refused when the rules name no
        Altium 365 workspace, or name another one than workspace_url (compared as altium365.ws_target: host case and a
        trailing slash do not count). A dry run sends nothing and may name any workspace."""
        from .altium365 import ws_target
        conf = str(((rules or self.rules()).get("altium365") or {}).get("workspace") or "").strip()
        url = str(workspace_url or "").strip() or conf
        if dry_run:
            return url
        where = self._label(self.rules_in_use() or self.rules_file())
        if not conf:
            raise ValueError("no Altium 365 workspace is configured, so nothing was pushed: a real push goes only to the "
                             f"workspace named in the rules. Add it to {where}:\n[altium365]\nworkspace = \"{url or 'https://<you>.365.altium.com'}\"\n"
                             "(`ecadlib altium365 workspaces` lists the workspaces your token can see). A dry run needs no setting.")
        if ws_target(url) != ws_target(conf):
            raise ValueError(f"{url} is not the Altium 365 workspace this library publishes to ({conf}, [altium365] "
                             f"workspace in {where}), so nothing was pushed. To publish there, change [altium365] "
                             "workspace in the rules first. A dry run to any workspace is still allowed.")
        return url

    def _altium365_push(self, bom, workspace_url, dry_run, lib_plan, rules, agreed=None):
        import time
        from . import altium365 as A, change_gate as CG
        if not dry_run:                               # change control: a hand edit since the last writer settles first
            CG.publish_guard(lib_plan, json.loads(lib_plan.read_text(encoding="utf-8")), "altium365", rules=rules)
        items, policy = self._a365_items(bom, rules)
        client = None if dry_run else A.Nexar(_nexar_token())
        shas = None
        if agreed is not None:
            # the ones up to date there go along: nothing is sent for them, and that this plan uses them is recorded
            names = {x["name"] for x in agreed["parts"]} | set(agreed["there"])
            items = [i for i in items if i["name"] in names]
            _, now, shas = self._a365_rehearse(client, items, workspace_url, rules, policy, lib_plan.parent)
            if now != agreed["digest"]:
                raise ValueError("nothing was pushed: a part, a model file or a setting changed while the push started. "
                                 "Call altium365_push again: the person is asked about the parts as they are now")
        t0 = time.time()
        results = A.push(items, client, workspace_url or "https://<workspace>", dry_run=dry_run, policy=policy,
                         rules=rules, folder=lib_plan.parent, **({} if agreed is None else {
                             "shas": shas, "on_send": agreed.get("on_send")}))
        if not dry_run:
            A.record_push(lib_plan.parent, t0, results)
        out = self.root / "altium365" / f"push_{'dry_run_' if dry_run else ''}{self._key(self._bom_path(bom))}.json"
        out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        return {"dry_run": dry_run, "results": results, "report": self.rel(out)}

    # ------------------------------------------------------------------ library rules (ecadlib.rules / rules_infer)
    def rules_file(self):
        """<workspace>/ecadlib.toml (or ecadlib_rules.json when only that exists)."""
        return next((self.root / n for n in RU.FILES if (self.root / n).is_file()), self.root / RU.FILES[0])

    def rules_in_use(self):
        """The rules file the workspace follows: its own, else the one every ecadlib command run here finds (the
        workspace's parents, then the current folder and its parents: `ecadlib init` writes ./ecadlib.toml). The
        tools the workspace runs by path (DbLib export, approvals, upkeep) search the same way, so all agree. None: no file."""
        f = self.rules_file()
        return f if f.is_file() else RU.find(self.root)

    def _label(self, p):
        return self.rel(p) if self._is_inside(p) else str(p)

    def rules(self):
        """The rules in use (rules_in_use) merged over the defaults (no file: ecadlib's own behaviour)."""
        f = self.rules_in_use()
        return RU.load(f) if f else RU.load({})

    def rules_info(self):
        f = self.rules_in_use()
        return {"file": self._label(f or self.rules_file()), "exists": bool(f), "text": RU.read_file(f) if f else "",
                "rules": RU.effective(self.rules()), "defaults": RU.DEFAULTS}

    def _given_path(self, p):
        """A folder or file a caller named: absolute as given, relative to the workspace (where --confine checks it),
        never to the folder the server was started in."""
        q = Path(str(p).strip()).expanduser()
        return str(q if q.is_absolute() else self.root / q)

    def _rules_sources(self):
        """What a scan looks at when the person names nothing: the --lib folders, uploaded BOMs and Altium 365 state."""
        out = list(self.libs) + [str(self.root / "uploads")]
        out += [str(p) for p in sorted(self.root.glob("**/a365_state.json")) if self._is_inside(p)]
        return out

    def propose_rules(self, paths=None, a365=None, choices=None, progress=None):
        """Scan existing libraries (Altium .SchLib/.PcbLib/.DbLib, parts tables, KiCad libraries, BOMs, Altium 365
        component lists) and propose rules with evidence and a confidence per setting. Nothing is written; the
        proposal's `toml` goes to save_rules. paths default to the workspace's --lib folders and uploaded BOMs.
        choices {setting key: value} answer the proposal's questions. A diff is included when a file exists."""
        from . import rules_infer as I
        paths, a365 = ([x] if isinstance(x, (str, Path)) else x for x in (paths, a365))   # one path, not its letters
        paths = [self._given_path(p) for p in (paths or []) if str(p).strip()] or self._rules_sources()
        if progress:
            progress(0, 1, "scanning " + ", ".join(Path(p).name for p in paths)[:80])
        out = I.propose(paths, [self._given_path(x) for x in (a365 or [])], choices,   # from the rules in force: a
                        existing=self.rules_in_use() or self.rules_file())          # workspace file replaces init's
                                                                                     # ./ecadlib.toml, so keep its settings
        out["paths"], out["file"] = paths, self.rel(self.rules_file())
        if progress:
            progress(1, 1, "done")
        return out

    def save_rules(self, text, overwrite=False):
        """Validate and write <workspace>/ecadlib.toml. An existing different file is only replaced with overwrite=True
        (kept as ecadlib.toml.bak); otherwise the diff comes back with needs_confirm, for the person to look at."""
        from . import rules_infer as I
        if not isinstance(text, str) or not text.strip():
            raise ValueError("no rules text given")
        res = I.save(text, self.rules_file(), bool(overwrite))
        res["path"] = self.rel(self.rules_file())
        if res.get("backup"):
            res["backup"] = self.rel(res["backup"])
        return res

    # ------------------------------------------------------------------ house style (ecadlib.house_style)
    def _style_file(self):
        from . import house_style as HS
        return HS.profile_path(self.rules(), self.root)

    def house_style(self):
        """The learned house style: settings, description patterns, value formats, pin notation, the person's
        direction and the model's guide. {exists: False} before `learn_house_style`."""
        from . import house_style as HS
        f = self._style_file()
        prof = HS.load(self.rules(), path=f) if f.is_file() else None
        if not prof:
            return {"exists": False, "file": self._label(f)}
        return {"exists": True, "file": self._label(f), "summary": HS.summary(prof),
                **{k: prof.get(k) for k in ("learned_at", "learned_from", "components", "categories", "settings", "descriptions",
                                            "param_formats", "param_presence", "pins", "direction", "guide")}}

    def learn_house_style(self, paths=None, direction=None, ai=False, model=None, progress=None, approved_usd=None,
                          over_limit_ok=False, price_unknown_ok=False, ask_first=False):
        """Learn the house style from the person's library (paths default to the --lib folders), keep their direction
        (a line or a list of lines, added to what is there), and with ai=True have the configured model write the
        guide and the settings the direction implies. Writes <workspace>/house_style.json; ecadlib.toml is untouched.
        ask_first=True (the web UI): with ai, the scan is saved and the guide request only priced ("ai", an
        ecadlib.ai_cost quote); style_guide() sends it once the person approved that."""
        from . import house_style as HS
        paths = [paths] if isinstance(paths, (str, Path)) else paths
        paths = [self._given_path(x) for x in (paths or []) if str(x).strip()] or self._rules_sources()
        direction = [direction] if isinstance(direction, str) else list(direction or [])
        f = self._style_file()
        old = HS.load(self.rules(), path=f) if f.is_file() else None
        if progress:
            progress(0, 2 if ai else 1, "scanning " + ", ".join(Path(x).name for x in paths)[:80])
        prof = HS.learn(paths, None, direction, old)
        prof["_file"] = str(f)
        if ai and ask_first:
            HS.save(prof, f)
            return dict(self.house_style(), ai=self.style_quote(model))
        if ai:
            if self.offline:
                raise ValueError(STYLE_OFFLINE)
            if progress:
                progress(1, 2, "the model is writing the guide")
            HS.write_guide(prof, self.rules(), model)
        HS.save(prof, f)
        return self.house_style()

    def style_quote(self, model=None):
        """What having the model write the house style guide costs (ecadlib.ai_cost), sending nothing."""
        from . import ai_cost as AC, house_style as HS
        prof = self._style_or_raise()
        from . import llm as LL
        system, user, schema, ref, _ = HS.guide_request(prof, self.rules(), model)
        key = bool(LL.key_for(HS.model_info(self.rules(), model)[0]["ep"]))
        q = AC.style_quote(system, user, schema, ref, self.rules(), key_set=key)
        if q and self.offline:                         # --offline: the guide waits for a run without it
            q["text"] = q["text"].split(". No API key")[0].rstrip(".") + f". {STYLE_OFFLINE}."
            q["offline"] = True
        return q

    def style_guide(self, approved_usd=None, over_limit_ok=False, price_unknown_ok=False, model=None, progress=None):
        """The model writes the house style guide after the person approved style_quote()'s cost; "ai_cost" puts
        what it really cost next to the estimate."""
        from . import ai_cost as AC, house_style as HS
        if self.offline:
            raise ValueError(STYLE_OFFLINE)
        q = self.style_quote(model)
        self._approve_cost(q, approved_usd, over_limit_ok, price_unknown_ok, "the house style guide")
        prof = self._style_or_raise()
        if progress:
            progress(1, 2, "the model is writing the guide")
        g = HS.write_guide(prof, self.rules(), model)
        HS.save(prof, self._style_file())
        got = {"usd": g.get("usd") or 0.0, "reads": 1, "models": [g.get("model")], "unpriced": int(g.get("usd") is None)}
        return dict(self.house_style(), ai_cost=AC.after(q, got))

    def style_direction(self, text=None, clear=False):
        """Add a line of direction (what the person wants new parts to look like); clear=True removes the old ones."""
        from . import house_style as HS
        f = self._style_file()
        prof = (HS.load(self.rules(), path=f) if f.is_file() else None) or {"schema_version": HS.SCHEMA_VERSION,
                                                                           "direction": [], "learned_from": []}
        if clear:
            prof["direction"] = []
        if text:
            HS.add_direction(prof, text)
        HS.save(prof, f)
        return {"file": self._label(f), "direction": [d["text"] for d in prof.get("direction") or []]}

    def check_house_style(self, bom, part=None):
        """How far each part of a BOM's plan is from the house style: per part, the findings code can fix and the
        ones a person has to (a missing house parameter, a name pattern)."""
        from . import house_style as HS
        _, _, items = self._plan(bom)
        prof = self._style_or_raise()
        return {it["name"]: HS.check_item(it, prof, self.rules()) for it in items if not part or it["name"] == part}

    def restyle_quote(self, items, prof, model=None, only=None):
        """What the model's rewording of apply_house_style(ai=True) costs (ecadlib.ai_cost), sending nothing: every
        request it would make is built and priced."""
        import copy
        from . import ai_cost as AC, ds_route as DR, house_style as HS, llm as LL
        inf = HS.model_info(self.rules(), model)[0]
        ref, bodies = inf["ep"]["ref"], []

        def send(body):
            bodies.append(body)
            raise HS.StyleError("priced, not sent")
        HS.adapt_with_model(copy.deepcopy(items), prof, self.rules(), model, send=send, only=only, say=lambda *a: None)
        usd = worst = 0.0
        for b in bodies:
            tin = len(json.dumps(b, ensure_ascii=False)) // 3 + 50
            p = DR.prices(ref, tin)
            if not p:
                usd = worst = None
                break
            usd += (tin * p[0] + 2000 * p[1]) / 1e6
            worst += (tin * p[0] + b.get("max_tokens", 8000) * p[1]) / 1e6 * 2.2     # + one retry when it does not fit
        q = AC.request_quote("style-apply", ref, None if usd is None else round(usd, 4),
                             None if worst is None else round(worst, 4), self.rules(), key_set=bool(LL.key_for(inf["ep"])),
                             what=f"Rewording to the house style asks the model {len(bodies)} time(s)")
        q["requests"] = len(bodies)
        q["names"] = [str(it["name"]) for it in items if not only or it["name"] in only]    # (what a yes over MCP is for)
        return q

    def apply_house_style(self, bom, ai=False, model=None, dry_run=True, part=None, approved_usd=None,
                          over_limit_ok=False, price_unknown_ok=False):
        """Adapt a BOM's plan to the house style: exact fixes by code, and with ai=True rewording by the model
        (checked: no new numbers, no identity fields). dry_run (default) shows the changes and writes nothing.
        ai=True costs money: without approved_usd nothing is sent and the result's "ai" is the quote
        (restyle_quote); with the amount the person approved, the model is asked (dry run or not)."""
        from . import house_style as HS
        prof = self._style_or_raise()
        import copy
        _, plan_f, items = self._plan(bom)
        start = copy.deepcopy(items)
        only = {part} if part else None
        done = HS.adapt_items(items, prof, self.rules(), only)
        rejected = []
        quote = None
        if ai:
            from . import llm as LL
            if self.offline or LL.paid_off(self.rules()):
                raise ValueError("--offline: the model is not asked; run without --offline to reword with it" if self.offline
                                 else LL.PAID_OFF)
            quote = self.restyle_quote(items, prof, model, only)
            if approved_usd is None and not (price_unknown_ok and not quote["price_known"]):
                return {"changes": done, "rejected": [], "written": False, "plan": self.rel(plan_f), "ai": quote,
                        "text": "the model was not asked: approve the quote (approved_usd) to have it reword the parts"}
            if not quote["key_set"]:
                raise ValueError(quote["text"])
            self._approve_cost(quote, approved_usd, over_limit_ok, price_unknown_ok, plan_f.parent)
            more, rejected = HS.adapt_with_model(items, prof, self.rules(), model, only=only)
            for k, v in more.items():
                done.setdefault(k, []).extend(v)
        if done and not dry_run:                  # the plan as it is now, its decisions kept; change control (#105)
            with self._plan_lock(bom):            # (the model call above holds no lock: decisions go on meanwhile)
                HS.write_restyled(plan_f, start, items, done, rejected, self.rules(), held_hint=False)
        r = {"changes": done, "rejected": rejected, "written": bool(done) and not dry_run, "plan": self.rel(plan_f)}
        if quote:
            r["ai"] = quote
        return r

    def _style_or_raise(self):
        from . import house_style as HS
        f = self._style_file()
        prof = HS.load(self.rules(), path=f) if f.is_file() else None
        if not prof:
            raise ValueError("no house style yet: learn it from the library first (learn_house_style)")
        return prof

    def file_formats(self, migrate=False):
        """Versioned files in this workspace (ecadlib/migrate.py): kind, version, ok / old / new. migrate=True brings
        old ones to this version (backups in .ecadlib_backup/ next to them); files from a newer ecadlib are refused."""
        from . import migrate as MG
        rows = MG.migrate_tree(self.root, dry_run=not migrate, log=lambda *a: None)
        for r in rows:
            r["path"] = self.rel(Path(r["path"]))
        return {"rows": rows, "old": sum(r["state"] == "old" for r in rows),
                "newer": sum(r["state"] in ("new", "error") for r in rows), "migrated": bool(migrate)}

    def rebuild_check(self, bom):
        """Rebuild the BOM's library from its library.lock.json offline in a temporary copy (ecadlib/rebuild.py) and
        report per part and file: identical, identical after normalising dates, or drift; and inputs that changed."""
        from . import rebuild as RB
        d = self._librarian_dir(self._bom_path(bom))
        if not (d / RB.LOCK).is_file():
            raise ValueError("no library.lock.json for this BOM yet: run the librarian (Fill missing parts) first")
        rep = RB.check(d, log=lambda *a: None)
        rep["lock"] = self.rel(Path(rep["lock"]))
        return rep

    def visual_check(self, target, datasheet=None, pages=None, symbol=None, render_only=False, client=None,
                     approved_usd=None, over_limit_ok=False, price_unknown_ok=False):
        """Claude visual proof (ecadlib.visual_check): render our footprint / symbol (TOP VIEW, pin 1, pitch, grid)
        next to the datasheet pages and ask Claude whether they match. target: a part name in this workspace
        (approved footprint, librarian plan) or a workspace path to a .kicad_mod / package spec .json. Writes the
        pictures and proof.json under agent/proofs/<part>/. No API key -> verdict "skipped" (pictures still written).
        The Claude call costs money: it is made only with approved_usd, the amount the person approved of the quote
        a render_only run returns as "ai" (held to it as [agent.proof] max_cost_usd); without it ValueError."""
        from . import visual_check as VC
        from .confirm import caller                    # whose link it is: only the person's may point into their network
        item = {"datasheet": datasheet, "pages": pages, "symbol": None,
                "datasheet_from": datasheet and ("visual_check (an assistant's link)" if caller() else "visual_check")}
        try:
            p = self.inside(target)
        except ValueError:
            p = None
        if p is not None and p.is_file():
            item.update(footprint=str(p), part=p.stem)
        else:
            found = VC._find_part(str(target), self.root)
            if not found:
                raise ValueError(f"{target}: not a footprint file or a part in this workspace")
            item.update({k: v for k, v in found.items() if not item.get(k)}, part=str(target))
        if symbol:
            item["symbol"] = str(self.inside(symbol))
        if datasheet and not str(datasheet).startswith("http"):
            item["datasheet"] = str(self.inside(datasheet))
        if self.offline:                               # --offline: no download and no model call
            render_only = True
            ds = item.get("datasheet")
            if isinstance(ds, str) and ds.startswith("http"):
                from . import datasheet as D
                try:
                    D.PdfStore(self.root / "http_cache", offline=True).fetch(ds, item["datasheet_from"])
                except D.DatasheetError:
                    raise ValueError(f"offline: the datasheet {ds[:120]} was not downloaded before; run without "
                                     "--offline or pass a datasheet PDF in the workspace")
                item["datasheet"] = str(self.root / "http_cache" / "datasheets"
                                        / (hashlib.sha256(ds.encode()).hexdigest()[:24] + ".pdf"))
        out = self.root / "agent" / "proofs" / VC._slug(item["part"])     # one folder per part: '*/NOPB' parts too
        rules = self.rules()
        pr = VC.prove(item, self.root, rules, client=client, out_dir=out, render_only=True)
        est = pr.get("estimate")
        q = None
        from . import llm as LL
        if est and LL.paid_off(rules):                 # "No AI": the pictures, no price to approve
            pr["reason"] = f"{LL.PAID_OFF}; no visual proof was run (the pictures are written for a person to compare)"
        elif est:
            from . import ai_cost as AC
            cfg = VC._settings(rules)
            q = AC.request_quote("visual", pr.get("model") or cfg["model"], est.get("usd"), est.get("usd_max"), rules,
                                 what="The visual check asks the model once")
            q.pop("key_set", None)                     # the proof itself says "skipped" when no key is set
            q["text"] = q["text"].replace(" No API key is stored for it yet: add one on the setup page or with "
                                          "`ecadlib keys set`.", "")
            pr["ai"] = q
        if not render_only and q is not None:     # a paid call: only for the amount the person approved
            cap, unknown_ok = self._approve_cost(q, approved_usd, over_limit_ok, price_unknown_ok, f"visual check of {target}")
            import copy
            rules = copy.deepcopy(rules)
            pc = rules.setdefault("agent", {}).setdefault("proof", {})
            own = float(pc.get("max_cost_usd") or 0)      # the person's own [agent.proof] cap still holds
            pc["max_cost_usd"] = min(cap, own) if cap and own else cap or own
            pr = dict(VC.prove(item, self.root, rules, client=client, out_dir=out, render_only=False, yes=unknown_ok), ai=q)
        pr["proof_file"] = self.rel(VC.write_proof(pr, out / "proof.json"))
        pr["images"] = {k: [self.rel(f) for f in v] for k, v in pr["images"].items()}
        return pr

    def export_parts(self, bom, fmt="csv", include_held=False, name="ecadlib"):
        """The library's parts table (stable columns, ecadlib.parts_export) for a BOM's plan, as reports/parts_<bom>.<fmt>."""
        from . import parts_export as PE
        if fmt not in ("csv", "json", "xlsx"):
            raise ValueError(f"format must be csv, json or xlsx, not {str(fmt)[:20]!r}")
        bom_path, plan_f, items = self._plan(bom)
        out = self.root / "reports" / f"parts_{self._key(bom_path)}.{fmt}"
        rows = PE.rows(plan_f, name, include_held, rules=self.rules_in_use(), previous=PE.previous_rows(out, fmt))
        out = PE.write(rows, out, fmt)
        from . import ds_assistant as DA              # (the table can be given back as a BOM: its links keep their origin)
        DA.mark_bom(out, any(i.get("bom_from") == "assistant" for i in items))
        return {"file": self.rel(out), "parts": len(rows), "columns": PE.COLUMNS}

    def kicad_dblib(self, bom, name="ecadlib", driver=None, include_held=False):
        """KiCad files (kicad-export) plus a KiCad database library (.kicad_dbl + SQLite) for a BOM's plan, in kicad/<bom>/."""
        from . import kicad_dblib as KD
        from .kicad_export import kname
        bom_path, plan_f, _ = self._plan(bom)
        out = self.root / "kicad" / self._key(bom_path)
        rep = KD.build(plan_f, out, kname(str(name))[:60], include_held, self.rules_in_use(), driver or KD.DEFAULT_DRIVER,
                       export=True, http=CachedHTTP(self.root / "http_cache", offline=self.offline), log=lambda *a: None)
        return {"folder": self.rel(out), "files": [self.rel(p) for p in sorted(out.iterdir()) if p.is_file()],
                "tables": rep["tables"], "skipped": rep["skipped"], "warnings": rep["warnings"],
                "kicad_export": rep.get("kicad_export")}

    def parity(self, bom, kicad=False, name="ecadlib"):
        """KiCad vs Altium parity of a BOM's library (ecadlib.parity): the plan's .kicad_mod against its .PcbLib / .SchLib,
        or with kicad=True the KiCad export in kicad/<bom>/ (run kicad_dblib first) against the Altium files, its
        .kicad_dbl rows included. Report in reports/parity_<bom>.md / .json. Never touches the network."""
        from . import parity as PY
        from .kicad_export import kname, libname
        bom_path, plan_f, _ = self._plan(bom)
        kdir = None
        if kicad:
            kdir = self.root / "kicad" / self._key(bom_path)
            lib = kname(str(name))[:60]                       # what kicad_dblib passes on; its files: libname(lib)
            if not any((kdir / f"{n}.kicad_sym").is_file() for n in (lib, libname(lib))):
                raise ValueError(f"no KiCad export in {self.rel(kdir)} yet: run kicad_dblib (or kicad-export) first")
        rep = PY.check_plan(plan_f, kdir, kname(str(name))[:60] if kdir else None, rules=self.rules_in_use())
        stem = PY.write_report(rep, self.root / "reports" / f"parity_{self._key(bom_path)}")
        bad = [p for p in rep["parts"] if p["result"] == "mismatch"]
        return {"mode": rep["mode"], "ok": rep["ok"], "counts": rep["counts"], "report": self.rel(report_file(stem, ".md")),
                "mismatches": {p["part"]: [d["msg"] for d in p["diffs"] if d["level"] == "error"][:20] for p in bad},
                "database": [d["msg"] for d in rep["database"]][:50]}

    def tool_packages(self, bom, name="ecadlib", kicad=8, include_held=False):
        """Packages that plug into the tools themselves, for a BOM's plan, in packages/<bom>/: a KiCad Plugin and
        Content Manager zip (kicad_pcm) and the Altium hand-off folder (altium_pkg: .LibPkg, install script, DbLib)."""
        from . import altium_pkg as AP, kicad_pcm as KP
        from .kicad_export import kname
        bom_path, plan_f, _ = self._plan(bom)
        lib = kname(str(name))[:60]
        out = self.root / "packages" / self._key(bom_path)
        pcm = KP.build(plan_f, out / "kicad", lib, kicad=int(kicad), include_held=include_held,
                       http=CachedHTTP(self.root / "http_cache", offline=self.offline), log=lambda *a: None)
        try:                                           # Altium: release-checked parts only (include_held is KiCad's)
            alt = AP.build(plan_f, out / "altium", lib, rules=self.rules_in_use(), log=lambda *a: None)
        except AP.NothingReleased as e:                # every part held: the KiCad zip above is still the answer
            alt = {"libpkg": None, "script": None, "dblibs": [], "documents": [],
                   "problems": [str(e).split(": ", 1)[-1] + " (Altium packages carry released parts only)"]}
        return {"folder": self.rel(out),
                "kicad": {"zip": self.rel(Path(pcm["zip"])), "version": pcm["version"], "nickname": pcm["nickname"],
                          "symbols": pcm["symbols"], "footprints": pcm["footprints"], "problems": pcm["problems"],
                          "held_in_library": pcm["held_in_library"]},
                "altium": {"folder": self.rel(out / "altium"), "libpkg": alt["libpkg"], "script": alt["script"],
                           "dblibs": alt["dblibs"], "documents": len(alt["documents"]), "problems": alt["problems"],
                           "held_in_library": alt.get("held_in_library") or []}}

    def altium_menu(self, win_dir=None, name="ecadlib", command="", port=8765):
        """The "ecadlib" menu for Altium (ecadlib.altium_menu) in altium_menu/: a DelphiScript project whose entries
        add a part from its MPN, check the focused project's BOM and open the review queue, all in this workspace
        (settings use relative paths: workspace=.., library=..\\altium_library). win_dir: the Windows folder the
        altium_menu folder is in on the Altium PC, for the ready-made menu file (.DXPPrf)."""
        from . import altium_menu as AM
        out = self.root / "altium_menu"
        rep = AM.build(out, "..", "..\\altium_library", name, command, win_dir or None, int(port))
        return {"folder": self.rel(out), "files": [self.rel(p) for p in sorted(out.iterdir()) if p.is_file()],
                "written": rep["written"], "kept": rep["kept"], "menu_file": rep["menu_file"], "problems": rep["problems"],
                "procedures": rep["procedures"], "menu_entries": rep["menu_entries"]}

    def example_specs(self):
        d = Path(__file__).resolve().parent / "package_specs"      # shipped as package data
        return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))} if d.exists() else {}

    # ------------------------------------------------------------------ setup check and summary (ecadlib.doctor / ws_status)
    def status(self):
        """One-screen summary (read-only): parts per librarian plan, held, waiting for sign-off, last triage, last
        upkeep. Paths are relative to the workspace."""
        from . import ws_status
        return ws_status.status(self.root)

    def doctor(self):
        """The `ecadlib doctor` checks for this workspace and its --lib folders: each {check, level OK/WARN/FAIL,
        detail, hint}. API keys are reported by name only."""
        from . import doctor
        rf = self.rules_in_use()
        return doctor.run(self.root, self.libs, str(rf) if rf else None)

    # ------------------------------------------------------------------ plugins (ecadlib.plugins)
    def _provider_classes(self):
        """Triage sources: --providers when given, else [providers] order, else every built-in (today's default)."""
        from . import plugins as PL
        return PL.select(self.provider_names if self._providers_given else None, self.rules(),
                         default=[c.name for c in P.ALL])

    def _librarian_providers(self):
        """The librarian's sources: --providers when given, else None ([providers] order, else P.DEFAULT_ORDER,
        official APIs first, the same as `ecadlib librarian`)."""
        if not self._providers_given:
            return None
        lib = P.DEFAULT_ORDER.split(",")
        return ",".join(p for p in self.provider_names if p in lib) or None

    def plugins(self):
        """Installed provider / exporter plugins and the [providers] order in use."""
        from . import plugins as PL
        d = PL.describe()
        d["order"] = [c.name for c in self._provider_classes()]
        return d

    def plugin_export(self, name, bom):
        """Run exporter plugin `name` on the librarian plan of a BOM; files go to <ws>/exports/<name>/<bom stem>/."""
        from . import plugins as PL
        bom_path = self._bom_path(bom)
        plan = self._librarian_dir(bom_path) / "plan.json"
        if not plan.exists():
            raise ValueError("run the librarian on this BOM first (no plan.json)")
        out = self.root / "exports" / self.safe_name(name) / self.safe_name(bom_path.stem)
        files = PL.run_exporter(name, plan, out, self.rules())
        return {"exporter": name, "out": self.rel(out),
                "files": [self.rel(f) if self.root in Path(f).resolve().parents else str(f) for f in files]}


def _now(ts=None):
    t = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) if ts else datetime.datetime.now(datetime.timezone.utc)
    return t.replace(microsecond=0).isoformat()


def _nexar_token():
    tok = UC.secret("NEXAR_TOKEN")
    if not tok:
        from . import nexar_signin
        raise ValueError("no Altium 365 (Nexar) token: " + nexar_signin.hint())
    return tok


def _svg_outline(g):
    """fp_line / fp_rect / fp_poly -> list of (x, y) points (KiCad frame) and whether it is closed."""
    if g[0] == "fp_poly":
        return [(float(c[1]), float(c[2])) for c in sexpr.find(sexpr.first(g, "pts") or [], "xy")], True
    (x1, y1), (x2, y2) = [(float(c[1]), float(c[2])) for c in (sexpr.first(g, "start"), sexpr.first(g, "end"))]
    return ([(x1, y1), (x2, y2)], False) if g[0] == "fp_line" else ([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], True)


def footprint_geometry(kicad_mod):
    """What the preview draws, from the .kicad_mod itself (KiCad frame, y down): courtyard and fab outlines, copper
    pads (rotation, rounded corners, polygon pads) and drills. Each item carries its points for the bounds."""
    t = sexpr.parse(kicad_mod)
    out = {"crtyd": [], "fab": [], "pads": [], "holes": []}
    for kind in ("fp_line", "fp_rect", "fp_poly"):
        for g in sexpr.find(t, kind):
            layer = (sexpr.first(g, "layer") or [None, None])[1]
            if layer in ("F.CrtYd", "F.Fab"):
                out["crtyd" if layer == "F.CrtYd" else "fab"].append(_svg_outline(g))
    for p in sexpr.find(t, "pad"):
        at, size = sexpr.first(p, "at"), sexpr.first(p, "size")
        x, y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        w, h = float(size[1]), float(size[2])
        layers = (sexpr.first(p, "layers") or ["layers"])[1:]
        a = math.radians(-rot)                                         # KiCad: + is counter-clockwise on screen
        tf = lambda u, v: (x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a))
        d = sexpr.first(p, "drill")
        if d:
            vals = [float(v) for v in d[1:] if isinstance(v, str) and v != "oval"]
            dw, dh = vals[0], vals[1] if len(vals) > 1 else vals[0]
            out["holes"].append({"x": x, "y": y, "w": dw, "h": dh, "rot": rot,
                                 "pts": [tf(sx * dw / 2, sy * dh / 2) for sx in (-1, 1) for sy in (-1, 1)]})
        if p[2] == "np_thru_hole" or not any(l.endswith(".Cu") for l in layers):
            continue                                                   # holes only; paste windows aren't copper
        shape = p[3]
        pad = {"num": str(p[1]), "x": x, "y": y, "w": w, "h": h, "rot": rot}
        if shape == "custom":
            polys = [[tf(float(c[1]), float(c[2])) for c in sexpr.find(sexpr.first(g, "pts") or [], "xy")]
                     for g in (sexpr.first(p, "primitives") or [])[1:] if g[0] == "gr_poly"]
            pad["polys"] = [q for q in polys if len(q) > 2]
        r = {"circle": 0.5, "oval": 0.5}.get(shape, 0.0)
        rr = sexpr.first(p, "roundrect_rratio")
        if shape == "roundrect" and rr:
            r = float(rr[1])
        pad["r"] = r * min(w, h)
        pad["pts"] = [tf(sx * w / 2, sy * h / 2) for sx in (-1, 1) for sy in (-1, 1)] + [q for poly in pad.get("polys", []) for q in poly]
        out["pads"].append(pad)
    return out


_SVG_IDS = itertools.count(1)


def footprint_svg(rep, scale=40, kicad_mod=None):
    """Top view: copper pads (pin 1 highlighted), drills, exposed pad, fab body and courtyard. KiCad Y points down,
    as SVG's does. The view box fits what is drawn (through-hole connectors put pin 1, not the centre, at 0,0).
    kicad_mod: draw from the footprint itself (rotation, polygon pads, holes); else from the report's numbers.
    The UI colours it like Altium's PCB editor: a black board under a 0.5 / 2.5 mm grid, pad numbers on the copper,
    and the footprint's origin as a cross. Through-hole pads (a drill at the pad) get the extra class "tht"."""
    f = lambda v: f"{float(v):.4f}".rstrip("0").rstrip(".")
    body, pts = [], []
    if kicad_mod:
        geo = footprint_geometry(kicad_mod)
        for cls in ("fab", "crtyd"):
            for line, closed in geo[cls]:
                pts += line
                d = " ".join(f"{f(x)},{f(y)}" for x, y in line)
                body.append(f'<{"polygon" if closed else "polyline"} class="{cls}" points="{d}"/>')
        pads = geo["pads"]
    else:
        bb = rep.get("courtyard_bbox")
        if not bb:
            cx, cy = float(rep["courtyard"][0]) / 2, float(rep["courtyard"][1]) / 2
            bb = (-cx, -cy, cx, cy)
        bb = [float(v) for v in bb]
        pts += [(bb[0], bb[1]), (bb[2], bb[3])]
        body.append(f'<rect class="crtyd" x="{f(bb[0])}" y="{f(bb[1])}" width="{f(bb[2] - bb[0])}" height="{f(bb[3] - bb[1])}"/>')
        if "EP" in rep:
            ew, eh = float(rep["EP"][0]), float(rep["EP"][1])
            body.append(f'<rect class="pad ep" x="{f(-ew / 2)}" y="{f(-eh / 2)}" width="{f(ew)}" height="{f(eh)}"/>')
        pads = []
        for p in rep["pads"]:
            x, y, w, h = (float(p[k]) for k in ("x", "y", "w", "h"))
            pads.append({"num": str(p["num"]), "x": x, "y": y, "w": w, "h": h, "rot": 0.0, "r": min(0.25, 0.25 * min(w, h)),
                         "pts": [(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)]})
        geo = {"holes": []}
    p1 = next((p["num"] for p in pads if p["num"] in ("1", "A1")), None)
    drilled = {(round(q["x"], 3), round(q["y"], 3)) for q in geo["holes"]}
    labels = []
    for p in pads:
        pts += p["pts"]
        cls = "pad p1" if p["num"] == p1 else "pad"
        if (round(p["x"], 3), round(p["y"], 3)) in drilled:
            cls += " tht"
        size = min(p["w"], p["h"]) * 0.55
        if size > 0:
            labels.append(f'<text class="padnum" x="{f(p["x"])}" y="{f(p["y"])}" font-size="{f(min(size, 0.6))}">'
                          f'{html.escape(p["num"])}</text>')
        num = html.escape(p["num"])                                    # the UI inserts this SVG as HTML
        tip = f'<title>pad {num}: {p["w"]:.3f} x {p["h"]:.3f} mm @ ({p["x"]:.3f}, {p["y"]:.3f})</title>'
        if p.get("polys"):
            body.append(f'<g class="{cls}">' + "".join(
                '<polygon points="' + " ".join(f"{f(x)},{f(y)}" for x, y in q) + '"/>' for q in p["polys"]) + tip + "</g>")
            continue
        rot = f' transform="rotate({f(-p["rot"])} {f(p["x"])} {f(p["y"])})"' if p["rot"] else ""
        body.append(f'<rect class="{cls}" x="{f(p["x"] - p["w"] / 2)}" y="{f(p["y"] - p["h"] / 2)}" width="{f(p["w"])}" '
                    f'height="{f(p["h"])}" rx="{f(p["r"])}"{rot}>{tip}</rect>')
    for q in geo["holes"]:
        pts += q["pts"]
        rot = f' transform="rotate({f(-q["rot"])} {f(q["x"])} {f(q["y"])})"' if q["rot"] else ""
        body.append(f'<rect class="hole" x="{f(q["x"] - q["w"] / 2)}" y="{f(q["y"] - q["h"] / 2)}" width="{f(q["w"])}" '
                    f'height="{f(q["h"])}" rx="{f(min(q["w"], q["h"]) / 2)}"{rot}/>')
    m = 0.6
    x0, y0 = min(x for x, _ in pts) - m, min(y for _, y in pts) - m
    vw, vh = max(x for x, _ in pts) + m - x0, max(y for _, y in pts) + m - y0
    gid = f"fpgrid{next(_SVG_IDS)}"
    board = (f'<defs><pattern id="{gid}f" width="0.5" height="0.5" patternUnits="userSpaceOnUse">'
             f'<path class="grid" d="M0.5 0V0.5H0"/></pattern>'
             f'<pattern id="{gid}" width="2.5" height="2.5" patternUnits="userSpaceOnUse">'
             f'<rect width="2.5" height="2.5" fill="url(#{gid}f)"/><path class="grid major" d="M2.5 0V2.5H0"/></pattern></defs>'
             f'<rect class="board" x="{f(x0)}" y="{f(y0)}" width="{f(vw)}" height="{f(vh)}"/>'
             f'<rect class="board-grid" x="{f(x0)}" y="{f(y0)}" width="{f(vw)}" height="{f(vh)}" fill="url(#{gid})"/>')
    origin = '<path class="origin" d="M-0.4 0H0.4M0 -0.4V0.4"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{f(x0)} {f(y0)} {f(vw)} {f(vh)}" width="{vw * scale:.0f}" '
            f'height="{vh * scale:.0f}" class="fp">' + board + "".join(body) + "".join(labels) + origin + "</svg>")
