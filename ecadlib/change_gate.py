"""Change control: no library update can silently change a released part (#105).

Every writer that can replace a released part goes through one gate:

    with change_gate.Guard(lib_dir, "librarian", rules=rules) as g:     begin(): adopt parts released before change control
        ... the writer rewrites model files / plan fields ...
        g.settle(items)            each released part: fingerprint now vs its ledger head -> classified changes -> policy
        g.baseline(items)          parts released for the first time (status ready) get revision 1

    reasons = change_gate.publish_guard(plan, items, "kicad")   publishers (kicad-export, dblib-sync, altium365 push):
                                                                 settle hand edits, baseline, then publish only heads

Per released part (a ledger head exists) settle compares the fingerprint of what the writer left (ecadlib.fingerprint)
with the head's and classifies every difference (ecadlib.change_diff). The [change] policy turns classes into actions:

    [change]                   # ecadlib.toml
    identity = "hold"          # hold | warn            MPN, manufacturer, value
    electrical = "hold"        # hold | warn            pins, pin types, pin -> pad
    geometry_major = "hold"    # hold | warn | pass     pads moved / resized beyond tolerance, drills, 3D origin
    geometry_minor = "warn"    # hold | warn | pass     pad size within tolerance, margins, courtyard, 3D height
    cosmetic = "pass"          # hold | warn | pass     silk, fab, text, graphics, pin length, other fields
    approvers = 1              # people who must approve a held change; 2 = the two-person rule

pass / warn: a new ledger revision is recorded (warn adds the changes to the part's review notes). hold: the proposed
version (files + fields + fingerprint) goes to .ecadlib/proposed/<part>.json, the released files and fields are put
back, and the plan item carries `change` = {state: held, base, summary, changes}, so the library keeps the released part
until a person approves (`ecadlib part approve`, the web UI, the review list) or rejects it. A part whose file is
shared with a held part (two resistors on one Resistor.SchLib) is held with it, so a restored file never undoes a
recorded release. A proposal rejected before is held again without asking.

Writers (WRITERS) have a mode: `gate` (the rules above), `restyle` (style apply: may only produce cosmetic changes;
anything else is held as a bug), `observe` (the parked a365 pull: the workspace released it; recorded, never held; no writer uses it now) and `publish`.
tests/test_change_control.py fails when a module that writes library files is not in WRITERS or does not use the gate.

Released means: a ledger head exists. The first revision is recorded when a part passes the release check (status
ready); a part released before change control existed is adopted as it
is on disk when a writer first opens the folder (begin), before anything is rewritten."""
import json, os, re
from pathlib import Path

from . import change_diff as CD, fingerprint as FP, held_out, ledger as LG
from .holds import CHANGE_HOLD, PICK_ASKS
from . import __version__
from .cliutil import part_cmd, shell_word

ACTIONS = ("pass", "warn", "hold")
POLICY = {"identity": "hold", "electrical": "hold", "geometry_major": "hold", "geometry_minor": "warn", "cosmetic": "pass",
          "approvers": 1, "a365_transition": "", "unlisted": "hold"}
ALLOWED = {"identity": ("hold", "warn"), "electrical": ("hold", "warn")}
CLASS_KEY = {c: c.replace("-", "_") for c in CD.CLASSES}
RELEASED_STATUSES = ("ready",)
REBUILDERS = ("librarian",)                 # writers that build parts from their sources again
BUILDERS = ("librarian", "datasheet", "resolve")       # writers whose last build librarian_state.json describes
# what a librarian run says of a part whose datasheet it did not read this time (librarian.Run): no key, --offline, a
# read queued or priced and not sent. Only then is a lost symbol / footprint "not built again" rather than "built and
# held": a read that came back and was held (a cross-check disagreeing, a check failing) still proposes the change, so
# a person sees it (review of this change, 2026-12-01)
NOT_READ = re.compile(r"^(?:needs datasheet reader \(no API key\)|datasheet: --offline: datasheet not read|"
                      r"datasheet: queued for the batch|datasheet: waiting for your OK to read it|datasheet: pending|"
                      r"datasheet: not sent)")
UNREACHED = re.compile(r"^kicad: library index unavailable")       # the library itself was not reached (offline, no network)
READ_BACK = re.compile(r"^(?:datasheet reader\b|cross-check \(|datasheet: failed|pinout drawing: )")

# Every module that writes a library part (a .SchLib / .PcbLib / .kicad_mod or the plan fields a release is made of),
# and how it goes through the gate. tests/test_change_control.py checks this list against the code.
WRITERS = {
    "librarian": {"mode": "gate", "module": "ecadlib.librarian", "what": "librarian runs and re-runs (also rebuild in "
                  "place, fp-edit and ecadlib resolve's re-runs, which run the librarian)"},
    "resolve": {"mode": "gate", "module": "ecadlib.resolve", "what": "ecadlib resolve / review: a person picks a symbol or footprint"},
    "style-apply": {"mode": "restyle", "module": "ecadlib.house_style", "what": "ecadlib style apply (descriptions, value formats)"},
    "upstream-update": {"mode": "gate", "module": "ecadlib.upstream", "what": "upstream check-kicad --update / upkeep --apply"},
    "dedupe-merge": {"mode": "gate", "module": "ecadlib.dedupe", "what": "ecadlib dedupe --merge points a part at its keeper's files"},
    "datasheet": {"mode": "gate", "module": "ecadlib.datasheet", "what": "ecadlib datasheet batch: parts read from datasheets"},
    "approve": {"mode": "gate", "module": "ecadlib.change_cli", "what": "ecadlib part approve: a person releases a held change"},
    "revert": {"mode": "gate", "module": "ecadlib.change_cli", "what": "ecadlib part revert PART@REV: an older revision again"},
    "adopt": {"mode": "gate", "module": "ecadlib.change_cli", "what": "ecadlib part adopt: a person takes the files on disk "
              "as the release of a part whose ledger history was lost"},
    "release-allow": {"mode": "gate", "module": "ecadlib.release_check", "what": "release-check --allow, review's release "
                      "anyway, the web UI / MCP release check: a part a person released records its revision 1"},
    "hand-edit": {"mode": "gate", "module": "", "what": "a file changed outside ecadlib, found when a publisher opens the library"},
    "kicad-export": {"mode": "publish", "module": "ecadlib.kicad_export", "what": "KiCad library export"},
    "dblib-sync": {"mode": "publish", "module": "ecadlib.altium_dblib_sync", "what": "Altium DbLib / SVNDbLib sync"},
    "altium365-push": {"mode": "publish", "module": "ecadlib.altium365", "what": "Altium 365 release and updates"},
    # publishers that read plan.json: they publish the plan's fields (and plugins its files) after settled_plan
    "kicad-dblib": {"mode": "publish", "module": "ecadlib.kicad_dblib", "what": "KiCad database library (with or without --export)"},
    "export-parts": {"mode": "publish", "module": "ecadlib.parts_export", "what": "parts table for PLM / ERP (CLI, web UI, MCP)"},
    "plugin-export": {"mode": "publish", "module": "ecadlib.plugins", "what": "exporter plugins (CLI, web UI, MCP)"},
    # packagers: from a plan through kicad-export / dblib-sync
    "kicad-pcm": {"mode": "publish", "module": "ecadlib.kicad_pcm", "what": "KiCad PCM package (a plan, or a kicad-export folder "
                  "checked against its kicad_export.json)"},
    "altium-pkg": {"mode": "publish", "module": "ecadlib.altium_pkg", "what": "Altium hand-off folder (a plan through dblib-sync, "
                   "or a folder of your own libraries)"},
}
# Modules that call the Altium / KiCad file writers but never replace a released part: they write new files, the
# workspace model pool, test material or files a person names on the command line. The coverage test accepts these.
NOT_LIBRARY_WRITERS = {
    "ecadlib.altium_lib": "the writer itself (and its CLI, which writes the file a person names)",
    "ecadlib.kicad_import": "the converter: writes where it is told; librarian / upstream / resolve call it inside their gate",
    "ecadlib.footprint_gen": "the generator CLI writes the file a person names",
    "ecadlib.app": "the desktop / web app's model pool (<workspace>/altium_models): new files, an overwrite only when asked; "
                   "publishers gate these files per part (publish_guard)",
    "ecadlib.stdparts": "standard-part CLI output",
    "ecadlib.symbol_layout": "symbol CLI output",
    "ecadlib.testpack": "the test pack folder",
    "ecadlib.eval.golden": "eval golden files",
    "ecadlib.altium_native": "Altium's own rebuild of files ecadlib already wrote (same content, Altium's bytes)",
    "ecadlib.easy_setup": "setup copies",
    "ecadlib.firstrun": "the demo folder",
    "ecadlib.migrate": "backups of files it upgrades",
    "ecadlib.parity": "survey work folder",
    "ecadlib.rebuild": "rebuild --check copies the library to a temporary folder (in-place rebuild runs the librarian)",
    "ecadlib.approvals": "sign-off records only (not fingerprinted)",
    "ecadlib.review_cli": "release anyway (status only); its choices go through ecadlib.resolve (gated)",
    "ecadlib.change_cli": "ecadlib part: the gate's own approve / reject / revert",
    "ecadlib.change_gate": "the gate itself",
    "ecadlib.upkeep": "upkeep --apply reconverts through change_gate.guarded_rewrite (writer upstream-update)",
}


class ChangeError(Exception):
    """A change-control action refused (said in plain words; the CLI exits 2 without a traceback)."""
    plain_error = True
    hint = "`ecadlib part status` lists held changes; docs/change-control.md explains each step"

    def __init__(self, msg, hint=None):
        super().__init__(msg)
        if hint:
            self.hint = hint


class FilesMoved(ChangeError):
    """A part's files changed on disk between being classified (fingerprinted) and being recorded (snapshot): nothing
    was recorded; the writer classifies them again (settle) or leaves the part to the next writer."""

    def __init__(self, part):
        super().__init__(f"{part}: its files changed while the release was being recorded (an edit saved meanwhile); "
                         f"nothing was recorded", "run the command again: the files are classified as they are now")


# ---------------------------------------------------------------- policy
def policy(rules=None, start="."):
    from . import rules as RU
    try:
        r = RU.resolve(rules, start)
    except Exception:
        r = {}
    raw = dict((r or {}).get("change") or {})
    return normalize_policy(raw)


def normalize_policy(raw, where="[change]"):
    p = dict(POLICY)
    for k, v in (raw or {}).items():
        if k not in POLICY:
            raise ValueError(f"{where}: unknown key {k!r}; known: {', '.join(POLICY)}")
        p[k] = v
    for k in CLASS_KEY.values():
        ok = ALLOWED.get(k, ACTIONS)
        if p[k] not in ok:
            raise ValueError(f"{where} {k} = {p[k]!r}: must be {' or '.join(ok)}")
    try:
        p["approvers"] = int(p["approvers"])
    except (TypeError, ValueError):
        raise ValueError(f"{where} approvers = {p['approvers']!r}: a whole number (1, or 2 for the two-person rule)") from None
    if p["approvers"] < 1:
        raise ValueError(f"{where} approvers must be 1 or more")
    if p["unlisted"] not in ACTIONS:
        raise ValueError(f"{where} unlisted = {p['unlisted']!r}: must be {' or '.join(ACTIONS)}")
    if not isinstance(p["a365_transition"], str):
        raise ValueError(f"{where} a365_transition: the name of an Altium 365 life-cycle transition or state, as text")
    return p


def decide(changes, pol, mode="gate"):
    """-> {action: pass | warn | hold, why: [...], by_class: {class: action}}"""
    pol = pol or POLICY
    by = {}
    for c in changes:                          # "least": a change that is at least a warn whatever the policy says
        act = max(pol[CLASS_KEY[c["class"]]], c.get("least") or "pass", key=ACTIONS.index)
        by[c["class"]] = max(by.get(c["class"], "pass"), act, key=ACTIONS.index)
    action = max(by.values(), key=ACTIONS.index, default="pass")
    why = [f"{cls}: {act}" for cls, act in sorted(by.items(), key=lambda x: CD.RANK[x[0]])]
    if mode == "restyle":
        bad = [c for c in changes if c["class"] != "cosmetic"]
        if bad:
            action = "hold"
            why.insert(0, f"a restyle may only change cosmetics; this one changed {bad[0]['class']} ({bad[0]['text']}): "
                          "held (that is an ecadlib bug, please report it)")
    elif mode == "observe":
        action = "warn" if any(c["class"] != "cosmetic" for c in changes) else "pass"
        why.insert(0, "released in the workspace: recorded, not held")
    return {"action": action, "why": why, "by_class": by}


def _sides_now(f):
    """The recipe and STEP files beside library file f on disk, as Ledger.snapshot_files copies them ->
    {"ecadbuild": sha or None, "steps": {name: sha}}."""
    f = Path(f)
    side = f.with_name(f.name + ".ecadbuild")
    if not side.is_file():
        return {"ecadbuild": None, "steps": {}}
    return {"ecadbuild": LG.sha_bytes(side.read_bytes()),
            "steps": {s: LG.sha_bytes((f.parent / s).read_bytes()) for s in LG.step_files(f) if (f.parent / s).is_file()}}


def _built_by_recipe(f):
    """Problems between library file f and the build recipe beside it (<f>.ecadbuild, and the STEP files it names):
    Altium's own rebuild (altium_native, altium-pkg) makes the shipped library from the recipe, so a recipe that does
    not build f would ship something else than f. [] without a recipe."""
    from . import altium_lib as AL, altium_native as AN
    f = Path(f)
    rp = f.with_name(f.name + AN.EXT)
    if not rp.is_file():
        return []
    try:
        probs = AN.compare_one(f, rp)
        if f.suffix.lower() == ".pcblib":      # the STEP files it names: the 3D models the .PcbLib holds
            held = {LG.sha_bytes(bytes(b)) for fp in AL.read_pcblib(f) for m in (fp.get("models") or []) for b in m
                    if isinstance(b, (bytes, bytearray))}    # (a STEP file is text: CRLF alone is the same model)
            probs += [f"{s} is not a 3D model {f.name} holds" for s in LG.step_files(f)
                      if (f.parent / s).is_file() and not LG.eol_shas((f.parent / s).read_bytes()) & held]
    except Exception as e:                     # an unreadable recipe or library: not shown to build it
        probs = [f"{rp.name} cannot be compared with {f.name} ({type(e).__name__}: {e})"]
    return probs


def recipe_unmatched(item, head, base, rewrote=None):
    """A changed .SchLib / .PcbLib whose build recipe or 3D models changed too, while the recipe no longer builds that
    file -> [reason] (else []). The fingerprint reads the library file only, so a minor edit there (silkscreen: pass
    or warn) beside a moved pad in the recipe would be released, and Altium's rebuild ships the recipe's pad. Every
    ecadlib write of a library file writes its matching recipe; a writer that rewrote the file itself since begin()
    (rewrote(f, sha)) wrote its recipe with it. A library file still the head's bytes is _settle_sides' business."""
    out = []
    if not head:
        return out
    recs = {(Path(r["path"]) if Path(r["path"]).is_absolute() else Path(base) / r["path"]).resolve(): r
            for k, r in (head.get("files") or {}).items() if k in ("symbol", "footprint")}
    for kind in ("symbol", "footprint"):
        rel = (item.get(kind) or {}).get("file")
        if not rel:
            continue
        f = Path(rel) if Path(rel).is_absolute() else Path(base) / rel
        r = recs.get(f.resolve()) if f.is_file() else None
        if r is None:
            continue
        sha = LG.sha_bytes(f.read_bytes())
        if sha == r.get("sha256") or (rewrote and rewrote(f, sha)) or not LG.side_drift(r, f):
            continue
        probs = _built_by_recipe(f)
        if probs:
            more = f" and {len(probs) - 1} more" if len(probs) > 1 else ""
            out.append(f"the build recipe beside {f.name} changed and does not build it ({probs[0]}{more}): Altium's "
                       f"rebuild would ship the recipe, not the file (edit both with ecadlib fp-edit, or put the "
                       f"recipe back)")
    return out


def released(item):
    return item.get("status") in RELEASED_STATUSES


def lib_folder(plan_or_folder):
    p = Path(plan_or_folder)
    return p.parent if p.suffix.lower() == ".json" else p


def _user_key(who):
    from .approvals import user_key
    return user_key(who)


# ---------------------------------------------------------------- the guard
def _locked_step(fn):
    """A step that records into the ledger runs under the library lock and lets it go at its end (a lock begin() took
    is held through the writer's work to here)."""
    import functools

    @functools.wraps(fn)
    def step(self, *a, **k):
        self.hold_lock()
        try:
            return fn(self, *a, **k)
        finally:
            self.close()
    return step


# the verify line of a released part whose BOM line was edited and which this run could not build again (_hold_edited)
BOM_EDITED = "change: the BOM line changed ("
# cells of the line that make no other part by themselves (a description reworded, the maker's name in full): an edit of
# one counts only when the line builds the part no more ('RES 10k 1% 0805' on a released 0603 resistor)
WORDS = ("description", "manufacturer")


def line_of_head(it, head):
    """The BOM line of a revision an older ecadlib released (it kept no "built_from"), as far as the revision's own
    fields tell it from the line this item was built from: a cell that is not plainly the same is given as the
    revision's own text, so it counts as edited."""
    from .datasheet import lcsc_number
    from .kicad_index import package_of
    out, old, fp = dict(it["built_from"]), head.get("item") or {}, it.get("footprint") or {}

    def par(x, name):
        return str(next((p.get("value") for p in x.get("parameters") or [] if p.get("name") == name), None) or "").strip()
    for k, name in (("mpn", "Manufacturer Part Number"), ("value", "Value")):
        if par(old, name).casefold() != par(it, name).casefold():
            out[k] = par(old, name)
    ref = str((old.get("footprint") or {}).get("ref") or "")
    lib, _, land = str((head.get("source") or {}).get("footprint") or "").partition(":")
    if ref not in (fp.get("ref"), fp.get("bom_ref")):      # (KiCad's land under a name of its own, SOT-23_2: its KiCad name)
        out["footprint"] = land.split(":")[-1] if lib in ("kicad", "standard") else ref
    elif lib in ("kicad", "standard") and not any(out.get(k) for k in ("mpn", "lcsc", "footprint")) and \
            not package_of(out.get("value"), out.get("description")):
        out["footprint"] = land.split(":")[-1]             # nothing on the line names a land or a part to look one up for: it
        #                                                    was built on another line's (audit 2026-12-22)
    now, was = lcsc_number(ln=out), lcsc_number(old)
    if now and now != was:                     # (the BOM names none: a number the part search found is not the BOM's)
        out["lcsc"] = was or ""
    links = (par(old, "ComponentLink2URL"), par(old, "Datasheet"))
    if out.get("datasheet") and out["datasheet"] not in links:
        out["datasheet"] = next((u for u in links if u), "")
    return out


def _same_cell(name, a, b, own=False):
    """own: a land of the user's own library is in play, where SOT23 and SOT-23 can be two lands."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if name == "datasheet":                    # the same file opened at another page
        a, b = (re.sub(r"(?i)(?<=\.pdf)#.*$|#page=\d+$", "", u) for u in (a, b))
    if name == "mpn":                         # empty, 'N/A', 'DNP', 'TBD': no part number, however it is written
        from .bom_triage import placeholder_mpn
        a, b = ("" if placeholder_mpn(x) else x for x in (a, b))
    if name == "footprint" and not own:
        from .librarian import same_land_cell
        return same_land_cell(a, b)
    return a == b or name not in ("value", "datasheet") and "".join(a.split()).casefold() == "".join(b.split()).casefold()


def _same_part_said(name, now, was):
    """Both lines carry the same part number, so it says which part they are: an LCSC number that only one of them gives (an
    older ecadlib did not read every title of that column) and a value that reads the same (1nF / 1n) are no other part
    (review 2026-12-23: an update from 0.4.1 held 14 parts of two real lists that nobody had touched)."""
    from .altium_export import _fields_differ
    from .bom_triage import placeholder_mpn
    mpn = str(now.get("mpn") or "").strip()
    if not mpn or placeholder_mpn(mpn) or not _same_cell("mpn", mpn, was.get("mpn")):
        return False
    a, b = (str(x.get(name) or "").strip() for x in (now, was))
    return name == "lcsc" and not (a and b) or name == "value" and bool(a and b) and not _fields_differ("Value", a, b)


def not_read_this_run(it):
    """Whether this librarian run left the part's datasheet unread (NOT_READ) and got no read back for it (no
    READ_BACK line, no cross-check that disagreed)."""
    lib = it.get("librarian") or {}
    tried = [str(t) for t in lib.get("tried") or []]
    if (it.get("cross_check") or {}).get("status") == "disagreed" or any(READ_BACK.search(t) for t in tried):
        return False
    return any(NOT_READ.search(t) for t in tried)


class Guard:
    """One writer's pass over a library folder. Use as a context manager (begin on enter) or call begin() yourself."""

    def __init__(self, folder, writer, rules=None, user=None, log=None, base=None, chosen_by=None, adopt=None):
        """chosen_by: the person whose explicit choice this write is (ecadlib resolve / review): their choice counts as
        one approval, so with approvers = 1 it is released (decision "approved") once the chosen version passes the
        release check, with 2 it waits for one more. adopt: {part: reason} a person confirmed (`ecadlib part adopt`):
        those parts are recorded as they are on disk although the ledger shows they had a history."""
        if writer not in WRITERS:
            raise ValueError(f"writer {writer!r} is not in change_gate.WRITERS")
        self.folder = lib_folder(folder)
        self.base = Path(base) if base else self.folder
        self.writer, self.mode = writer, WRITERS[writer]["mode"]
        self.ledger = LG.Ledger(self.folder)
        self.rules = rules
        self.policy = policy(rules, self.folder)
        self.user = user
        self.log = log or (lambda *a, **k: None)
        self.report = []
        self.chosen_by = chosen_by
        self.adopt = dict(adopt or {})
        self.adopt_changes = {}                # part -> the changes a person accepted when adopting (part adopt)
        self.adopt_revision = {}               # part -> the revision an adopted part gets (never one it had before)
        self.pre = {}                          # path -> bytes on disk at begin() that are the released part
        self.pre_steps = {}                    # PcbLib path -> {STEP path: bytes} of a head recorded without its STEPs
        self.sides_seen = {}                   # library file path -> its recipe / STEP shas as _settle_sides left them
        self.written = {}                      # library file path -> (sha, recipe / STEP shas) as this writer wrote them
        self.built, self.skipped = set(), set()   # parts this run built / left as librarian_state.json has them: said by
        #                                           the builder (BUILDERS) before it settles
        self.picks = set()                     # parts this run built with a symbol / footprint that somebody picked (picks_kept)
        self.halves = ()                       # ... and the halves that a pick is of (resolve)
        self._lock = None
        self._begun = False                    # begin() ran: what the writer found on disk was checked there
        self.whole = None                      # the whole plan, as begin() was given it
        self._was_empty = None                 # the ledger had no line when this guard first looked
        self._empty_why = None                 # ... and the blob store or the stamp said it kept one

    def __enter__(self):
        self.begin()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def hold_lock(self):
        """Take the library lock (once) and read the ledger again: what another run recorded counts from here."""
        if self._lock is None:
            self._lock = LG.lock(self.folder)
            self.ledger.reload()

    def close(self):
        """Let the library lock go (also on leaving a `with`, and when the guard is dropped)."""
        if self._lock is not None:
            key, self._lock = self._lock, None
            LG.unlock(key)

    def who(self):
        from .approvals import identity
        return identity(self.user, cwd=self.folder)

    # ------------------------------------------------------------ before the writer
    def begin(self, items=None):
        """Adopt released parts that have no ledger head yet (a library from before change control), as they are on disk
        now. items: the plan as it is on disk (default: <folder>/plan.json). A part whose history the ledger lost (the
        blob store, the usage index or other ledger lines show it was released) is never adopted: LedgerError."""
        self.hold_lock()
        self._begun = True
        from . import altium_native as AN      # the library files this writer writes from here (R-G2-1)
        AN.listen(self)
        if items is None:
            items = read_plan(self.folder)
        self.whole = items                     # the whole plan: a pick settles its own part only
        n, lost = 0, []
        for it in items or []:
            head = self.ledger.head(it["name"]) if released(it) else None
            if released(it) and not head and self._has_files(it):
                why = self.lost_history(it["name"], it)
                if why and it["name"] not in self.adopt:
                    lost.append((it["name"], why))
                    continue
                fp = FP.of_item(it, self.base)
                if fp.get("notes"):            # an unreadable file is no released revision to keep
                    continue
                try:
                    self._release(it, fp, self.adopt_changes.get(it["name"], []) if why else [],
                                  {"action": "pass", "why": []}, decision="adopted" if why else "baseline",
                                  reason=self.adopt.get(it["name"]) or "adopted: released before change control recorded it",
                                  by=self.who() if why else None, min_rev=self.adopt_revision.get(it["name"]) if why else None)
                except FilesMoved:             # edited while it was recorded: adopted by the next writer
                    continue
                n += 1
            elif head:
                self._keep_bytes(it, head)
        self._refuse_lost(lost)
        if n:
            self.log(f"  change control: {n} released part(s) recorded as revision 1 (they were released before the ledger)")
        return n

    def lost_history(self, part, item=None):
        """Why the ledger must have known `part` although it has no release line for it (the ledger file was deleted,
        emptied or cut), or None. Adopting the disk then would hide whatever changed since: fail closed.
        item: the plan item, to compare its files on disk with what the librarian built (library.lock.json) when the
        whole ledger is gone; a writer passes it only before it writes (begin), a publisher always."""
        lg = self.ledger
        if self._was_empty is None:            # what the library held when this guard first looked (its own writes
            self._was_empty = not lg.lines()   # since are no sign of a lost history)
            self._empty_why = self._store_says() if self._was_empty else None
        if self._was_empty:
            if self._empty_why:
                return self._empty_why
            why = self.lock_check(item) if item is not None else None
            if why:
                return why
            why = self._exported_with_ledger(part)
            if why:
                return why
        for e in lg.history(part):
            if e.get("event") in ("publish", "retired", "superseded", "overwritten", "rebuilt") \
                    or e.get("base") is not None:
                return f"{LG.LEDGER} has {e.get('event')} lines for it but no release line"
        try:
            used = [(p, r) for p, r, _ in LG.used_in(self.folder, part) if r]
        except (OSError, ValueError):
            used = []
        if used:
            return f"{LG.USAGE} records revision r{used[0][1]} in use by {used[0][0]}"
        marks = lg.marks(part)
        if marks:
            return f"{LG.STORE}/marks records r{max(marks)[0]} of it as released"
        prop = lg.proposal(part)
        if prop and prop.get("base") is not None:
            return f"a held change to its revision r{prop['base']} waits in {LG.STORE}/proposed"
        return None

    def _store_says(self):
        """With the ledger missing or empty: the blob store or the migrate stamp says the library kept one -> why."""
        blobs = self.ledger.store / "blobs"
        if blobs.is_dir() and any(blobs.iterdir()):
            return f"{LG.LEDGER} is missing or empty, but {LG.STORE}/blobs holds released files"
        from . import migrate as MG
        try:
            kinds = (MG.read_stamp(self.folder) or {}).get("kinds") or {}
        except MG.SchemaTooNew:
            kinds = {}
        if "ledger" in kinds:
            return f"{MG.STAMP} says this library keeps {LG.LEDGER}, but the ledger is missing or empty"
        return None

    def lock_check(self, it):
        """Are the part's files on disk the ones the librarian built and recorded in library.lock.json? -> None when
        the lock has no record of them, "" when they are, else why not (another file, or other bytes: something
        changed them after the build). With no ledger at all, a difference means nothing says what changed: fail
        closed. A library from before change control whose files are as built adopts as before."""
        from . import rebuild as RB
        try:
            rec = (json.loads((self.folder / RB.LOCK).read_text(encoding="utf-8")).get("parts") or {}).get(it["name"])
        except (OSError, ValueError, AttributeError):
            return None
        if not isinstance(rec, dict):
            return None
        # a difference is a sign of a lost release only for a part the lock records as released when it was built: a
        # part held then (and fixed since by hand, resolve or review before its first release), or a lock from an
        # ecadlib that did not record the status (pre-#105 libraries edited after the build), says nothing
        evidence = rec.get("status") in RELEASED_STATUSES
        seen = False
        for half in ("symbol", "footprint"):
            r = rec.get(half) or {}
            recs = [(r.get("file"), r.get("sha256"), r.get("norm_sha256"), (it.get(half) or {}).get("file"))]
            k = r.get("kicad_mod") or {}
            if k.get("file"):
                recs.append((k["file"], k.get("sha256"), None, (it.get(half) or {}).get("kicad_mod") or k["file"]))
            for f, sha, norm, now in recs:
                if not f or not sha:
                    continue
                if now and Path(str(now)).as_posix() != Path(str(f)).as_posix():
                    return f"{RB.LOCK} records {half} file {f} as built, but the plan names {now}" if evidence else None
                p = self.base / f
                if not p.is_file():
                    continue
                if RB.file_sha(p) != sha and (not norm or RB.norm_sha(p) != norm):
                    return (f"{RB.LOCK} records other bytes for {f} than are on disk (changed after the librarian built "
                            f"it)") if evidence else None
                seen = True
        return "" if seen else None

    def _exported_with_ledger(self, part):
        """With no ledger at all: a KiCad export of this library (the workspace's kicad/<library>/) made by an ecadlib
        that keeps a ledger and listing the part -> the reason, else None."""
        plan = (self.folder / "plan.json").resolve()
        for f in (self.folder / "kicad_export.json", self.folder.parent.parent / "kicad" / self.folder.name / "kicad_export.json"):
            try:
                rep = json.loads(f.read_text(encoding="utf-8"))
                if not rep.get("change_control") or Path(rep.get("plan") or "").resolve() != plan:
                    continue
            except (OSError, ValueError, AttributeError, TypeError):
                continue
            if any(p.get("part") == part and p.get("symbol") and p.get("status") in RELEASED_STATUSES for p in rep.get("parts") or []):
                return f"{f} shows it was exported from this library, by an ecadlib that keeps a ledger"
        return None

    def stored_fingerprint(self, part):
        """The newest fingerprint of `part` the library still holds after its ledger history was lost -> (fingerprint,
        where) or (None, None). Fingerprints stay in the blob store (they carry the part's name); one whose digest a
        surviving ledger line names as published or retired is preferred, the newest file otherwise. Held changes keep
        their fingerprints in the store too: one a surviving line or a proposal names as held is never taken."""
        hist = self.ledger.history(part)
        named = [e["digest"] for e in reversed(hist) if e.get("digest") and e.get("event") in ("publish", "retired")]
        held = {e["digest"] for e in hist if e.get("digest") and e.get("event") not in ("publish", "retired", "release")}
        held |= {p.get("digest") for p in self.ledger.proposals() if p.get("part") == part}
        found = self.ledger.stored_fingerprints(part)
        if not found:
            return None, None
        for d in named:
            hit = next((x for x in found if x[2]["hashes"].get("digest") == d), None)
            if hit:
                return hit[2], f"the fingerprint of digest {d[:12]} that {LG.LEDGER} still names"
        found = [x for x in found if x[2]["hashes"].get("digest") not in held]
        if not found:
            return None, None
        _, sha, fp = max(found, key=lambda x: (x[0], x[1]))
        return fp, f"the newest fingerprint of {part} in {LG.STORE}/blobs ({sha[:12]})"

    def lost_revision(self, part):
        """The revision a part whose ledger history was lost is adopted as: one above every revision the library
        still shows it had (surviving ledger lines, the usage index, a held change's base, one per released fingerprint
        left in the blob store), and never below 2: a lost history means it had a revision 1."""
        hist = self.ledger.history(part)
        seen = [int(v) for e in hist for v in (e.get("revision"), e.get("base")) if isinstance(v, int)]
        try:
            seen += [int(r) for _, r, _ in LG.used_in(self.folder, part) if r]
        except (OSError, ValueError, TypeError):
            pass
        seen += [int(p["base"]) for p in self.ledger.proposals() if p.get("part") == part and isinstance(p.get("base"), int)]
        seen += [r for r, _ in self.ledger.marks(part)]
        held = {e["digest"] for e in hist if e.get("digest") and e.get("event") not in ("publish", "retired", "release")}
        held |= {p.get("digest") for p in self.ledger.proposals() if p.get("part") == part}
        seen.append(len({f["hashes"].get("digest") for _, _, f in self.ledger.stored_fingerprints(part)} - held))
        return max([1] + seen) + 1

    def files_from_blobs(self, it, old):
        """The released files of a part whose ledger history was lost, found again in the blob store: for each of its
        files (symbol, footprint, .kicad_mod) the stored bytes that, with the others, fingerprint as `old` (its last
        stored fingerprint) -> {path relative to the library: bytes}, or None when no such set is there."""
        import shutil, tempfile
        kinds = LG.item_files(it)
        blobs = self.ledger.store / "blobs"
        if not kinds or not blobs.is_dir():
            return None
        heads = {"symbol": (b"\xd0\xcf\x11\xe0",), "footprint": (b"\xd0\xcf\x11\xe0",), "kicad_mod": (b"(footprint", b"(module")}
        cands = {k: [] for k in kinds}
        for p in sorted(blobs.glob("*/*")):
            try:
                with open(p, "rb") as f:
                    head = f.read(16)
            except OSError:
                continue
            for k in kinds:
                if head.startswith(heads[k]) and len(cands[k]) < 400:
                    cands[k].append(p)
        halves = {"symbol": ("symbol", "file"), "footprint": ("footprint", "file"), "kicad_mod": ("footprint", "kicad_mod")}

        def bad(paths, tmp):
            probe = json.loads(json.dumps(it, default=str))
            for k, src in paths.items():
                half, key = halves[k]
                probe[half] = dict(probe.get(half) or {}, **{key: str(src)})
            try:
                return [c for c in CD.diff_stored(old, FP.of_item(probe, tmp)) if c["class"] != "cosmetic"]
            except Exception as e:             # an unreadable candidate is no match
                return [{"class": "electrical", "text": str(e)}]

        with tempfile.TemporaryDirectory(prefix="ecadlib-adopt-") as tmp:
            chosen = {}
            for k, rel in kinds.items():       # start from the files on disk (copied, so nothing is touched)
                f = Path(rel) if Path(rel).is_absolute() else self.base / rel
                dst = Path(tmp) / k / Path(str(rel).replace("\\", "/")).name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if f.is_file():
                    shutil.copyfile(f, dst)
                chosen[k] = dst
            for k in kinds:                    # per file, the stored bytes that leave the fewest differences
                best = (len(bad(chosen, tmp)), None)
                for c in cands[k]:
                    shutil.copyfile(c, chosen[k])
                    n = len(bad(chosen, tmp))
                    if n < best[0]:
                        best = (n, c.read_bytes())
                if best[1] is not None:
                    chosen[k].write_bytes(best[1])
                else:                          # keep the disk's bytes for this file
                    f = Path(kinds[k]) if Path(kinds[k]).is_absolute() else self.base / kinds[k]
                    if f.is_file():
                        shutil.copyfile(f, chosen[k])
            if bad(chosen, tmp):
                return None
            return {kinds[k]: chosen[k].read_bytes() for k in kinds if chosen[k].is_file()}

    def _refuse_lost(self, lost):
        if not lost:
            return
        names = ", ".join(n for n, _ in lost[:8]) + (f" and {len(lost) - 8} more" if len(lost) > 8 else "")
        raise LG.LedgerError(
            f"{self.folder}: the ledger has no release of {names}, but the library shows it was released before "
            f"({lost[0][1]}); the files on disk are not taken as revision 1 without a person, so nothing was changed",
            f"restore {LG.LEDGER} from git (`git checkout -- {LG.LEDGER}` in the library folder); or, after checking the "
            f"files on disk by hand: ecadlib part adopt {shell_word(self.folder)} --part {shell_word(lost[0][0])} -m \"why\"")

    def _keep_bytes(self, it, head):
        """The files on disk now, when their bytes differ from the head's snapshot but they still are the released
        part (same fingerprint: rewritten with new timestamps, a simulation model attached). A hold puts these bytes
        back rather than the older snapshot, so nothing outside the fingerprint is lost."""
        recs = {str((self.base / r["path"]).resolve()): r for r in (head.get("files") or {}).values()}
        now = {}
        for p, r in recs.items():
            f = Path(p)
            side = f.with_name(f.name + ".ecadbuild")
            if r.get("ecadbuild") and "steps" not in r and side.is_file() and LG.sha_bytes(side.read_bytes()) == r["ecadbuild"]:
                # a head recorded before the ledger kept 3D models: keep the STEP files its (unchanged) recipe names
                self.pre_steps[p] = {str(f.parent / s): (f.parent / s).read_bytes() for s in LG.step_files(f)
                                     if (f.parent / s).is_file()}
            if f.is_file():
                b = f.read_bytes()
                if LG.sha_bytes(b) != r["sha256"]:
                    now[p] = b
                    side = f.with_name(f.name + ".ecadbuild")
                    if side.is_file():
                        now[str(side)] = side.read_bytes()
        if now and self._is_head(FP.of_item(it, self.base), head):
            self.pre.update(now)
            for p in recs:                     # and the 3D models their recipe names, as they are now
                f = Path(p)
                if p in now and p not in self.pre_steps:
                    self.pre_steps[p] = {str(f.parent / s): (f.parent / s).read_bytes() for s in LG.step_files(f)
                                         if (f.parent / s).is_file()}

    def wrote_library(self, f):
        """altium_native.note_written: ecadlib wrote library file f and its recipe now. Only while this guard's writer
        works (between begin() and its settle) is that the writer's own write."""
        if not self._begun or self.writer == "hand-edit":
            return
        f = Path(f)
        try:
            self.written[str(f.resolve())] = (LG.sha_bytes(f.read_bytes()), _sides_now(f))
        except OSError:
            pass

    def _rewrote(self, f, sha):
        """This writer rewrote file f (now sha) since begin(): it wrote f and its recipe and 3D models itself, and they
        are still the bytes it wrote. Bytes that only differ from begin()'s are no sign: an edit saved meanwhile by
        another program (Altium, an editor) is not announced and is checked like a hand edit (R-G2-1)."""
        if self.writer == "hand-edit" or not self._begun:
            return False
        mine = self.written.get(str(Path(f).resolve()))
        return mine is not None and mine[0] == sha and mine[1] == _sides_now(f)

    def _is_head(self, fp, head):
        """fp is the released revision: the same digest as the head's, or (a head an older ecadlib fingerprinted) as
        the head's snapshot fingerprinted again now."""
        d = fp["hashes"]["digest"]
        return d == head.get("digest") or d == ((self.ledger.fingerprint(head) or {}).get("hashes") or {}).get("digest")

    def _restore(self, files):
        """restore_files, preferring the bytes begin() kept for the same paths."""
        rest = {}
        for k, r in (files or {}).items():
            p = str((self.base / r["path"]).resolve()) if not Path(r["path"]).is_absolute() else str(Path(r["path"]).resolve())
            if p in self.pre:
                for f in (Path(p), Path(p + ".ecadbuild")):
                    data = self.pre.get(str(f))
                    if data is not None and (not f.is_file() or f.read_bytes() != data):
                        tmp = f.with_name(f.name + ".restore.tmp")
                        tmp.write_bytes(data)
                        os.replace(tmp, f)
            else:
                rest[k] = r
        self.ledger.restore_files(rest, self.base)
        for r in (files or {}).values():           # STEP files of a head recorded without them, or of bytes kept at
            p = str((self.base / r["path"]).resolve()) if not Path(r["path"]).is_absolute() else str(Path(r["path"]).resolve())
            if "steps" in r and p not in self.pre:  # begin(): as they were at begin()
                continue
            for s, data in self.pre_steps.get(p, {}).items():
                f = Path(s)
                if not f.is_file() or f.read_bytes() != data:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    tmp = f.with_name(f.name + ".restore.tmp")
                    tmp.write_bytes(data)
                    os.replace(tmp, f)

    def _has_files(self, it):
        return any((self.base / p if not Path(p).is_absolute() else Path(p)).is_file() for p in LG.item_files(it).values())

    def keep_edits(self, items):
        """Before a writer builds released parts again (librarian --refresh, rebuild in place, a changed BOM line):
        settle what is on disk now, so a hand edit is held (its bytes kept, a ledger line) before it is overwritten.
        items: the plan items as they are on disk. The library lock is held again for the writer's work."""
        rows = self.settle(items)
        self.hold_lock()
        return rows

    # ------------------------------------------------------------ after the writer
    @_locked_step
    def settle(self, items):
        """Compare every released part with its ledger head and apply the policy. -> report rows."""
        rows = self._settle(items)
        self._cards([*(self.whole or []), *items])
        self.report += rows
        for r in rows:
            self.log(f"  change {r['action']:<5} {r['part']:<28} {r['summary']}")
        return rows

    def _cards(self, items):
        """A change that waited already and one proposed or dropped just now that share a file are decided together: the
        digest and the questions on the first one's card (`change` in plan.json) are both parts', like the second's."""
        held = [it for it in items if (it.get("change") or {}).get("state") == "held"]
        for it in held if len(held) > 1 else ():
            prop = self.ledger.proposal(it["name"])
            if prop:
                it["change"] = held_block(prop, self.ledger)

    MOVED_TRIES = 3

    def _settle(self, items, tries=0):
        rows, todo, lands, held_files = [], {}, [], {}
        if not tries:                          # what this settle's _settle_sides leaves is what its releases copy
            self.sides_seen = {}
        for it in items:
            head = self.ledger.head(it["name"])
            if not head:
                continue
            if any(str(v).startswith(BOM_EDITED) for v in it.get("verify") or []):     # asked again at every settle
                it["verify"] = [v for v in it["verify"] if not str(v).startswith(BOM_EDITED)]
            if it["name"] in self.built:
                self._line_moved_on(it, head)
            elif it["name"] in self.skipped and self.build_held(it["name"]):
                self._still_waits(it, head)
                land = {"files": {k: r for k, r in (head.get("files") or {}).items() if k != "symbol"}}
                if self.written.keys() & self._paths_of(land):     # another part's build wrote the file this one is
                    lands.append(land)                             # released on: no change of this one, the file goes
                    if FP.of_item(it, self.base)["hashes"]["digest"] != head.get("digest"):       # back with the held
                        held_files.update((p, it["name"]) for p in self._paths_of(land))          # ones below
                    self._mark_unchanged(it, head)
                    continue
            new = FP.of_item(it, self.base)
            if self._is_head(new, head):
                self._rating_put_back(it, head)
                self._rebuilt_as_head(it, head)
                self._picked_as_head(it, head)
                self._note_rebuilt(it, head)
                self._mark_unchanged(it, head)
                self._settle_sides(it, head, new)
                continue
            old = self.ledger.fingerprint(head)
            lost = [k for k in ("symbol", "footprint") if old and old.get(k) is not None and new.get(k) is None]
            edited = self._bom_edited(it, head, words=True) if lost else ""
            reworded = edited and not self._bom_edited(it, head) and self._words_fit(it, head)
            if edited and not reworded:        # the released part is the old BOM line's, not this one's: never put back
                self._hold_edited(it, head, lost, edited)
                continue
            if lost and self.writer in REBUILDERS and (reworded or not_read_this_run(it)):   # a rebuild that found no symbol / footprint this run (its datasheet
                self._keep_head(it, head, lost)      # not read again: no key, priced only, a cache miss) proposes nothing
                continue
            if lost == ["footprint"] and self.writer in REBUILDERS and (it.get("librarian") or {}).get("passive") and (asks := self._line_asks(it, head)):
                self._keep_head(it, head, lost, asks)
                continue
            changes = CD.diff(old, new, (head.get("source"), it.get("source"))) if old else [{"class": "electrical", "area": "ledger", "what": "fingerprint",
                                                       "old": None, "new": None, "text": "the released fingerprint is missing"}]
            changes = self._rating_of_before(it, old, new) + changes
            self._settle_sides(it, head, new, old)  # also before a pass / warn release: it must not snapshot an edited
            if not changes:                         # recipe or STEP beside a .PcbLib that is still the released one
                self._mark_unchanged(it, head)
                continue
            if self.writer == "dedupe-merge":   # a merge onto the keeper's file swaps its 3D body too: a released
                for c in changes:               # part's body does not change with nobody's sign-off (R-FL-5)
                    if c.get("area") == "model":
                        c["least"] = "hold"
            dec = decide(changes, self.policy, self.mode)
            rej = self._rejected(it["name"], new) if dec["action"] == "hold" else None
            todo[it["name"]] = {"item": it, "head": head, "fp": new, "changes": changes, "dec": dec, "rejected": rej}
        for t in todo.values():                # a recipe edited beside an edited library file: not released
            if t["dec"]["action"] == "hold" or self.mode == "observe":
                continue
            why = recipe_unmatched(t["item"], t["head"], self.base, rewrote=self._rewrote)
            if why:
                t["dec"] = dict(t["dec"], action="hold", why=why + list(t["dec"].get("why") or []))
                t["rejected"] = self._rejected(t["item"]["name"], t["fp"])
        self._check_releases([t for t in todo.values() if t["dec"]["action"] != "hold"])
        for name, t in todo.items():
            if t["dec"]["action"] == "hold":
                for p in self._paths(t["item"]) | self._paths_of(t["head"]):
                    held_files.setdefault(p, name)
        grew = True
        while grew:                            # a part sharing a file with a held part is held with it
            grew = False
            for name, t in todo.items():
                if t["dec"]["action"] == "hold":
                    continue
                hit = next((p for p in self._paths(t["item"]) | self._paths_of(t["head"]) if p in held_files), None)
                if hit:
                    t["dec"] = dict(t["dec"], action="hold", why=[f"shares {Path(hit).name} with {held_files[hit]}, whose "
                                                                  f"change is held"] + t["dec"]["why"])
                    for p in self._paths(t["item"]) | self._paths_of(t["head"]):
                        held_files.setdefault(p, name)
                    grew = True
        if (self.chosen_by or self.writer == "resolve" or self.picks) and self.mode == "gate":     # a person's own choice (never of another
            # part whose BOM line changed), or an assistant's pick, which only waits, or one of these built again (librarian): who approves it
            # sees what is asked of it
            from . import release_check as RC
            picked = [t for name, t in todo.items() if t["dec"]["action"] == "hold"
                      and (name in self.picks if self.picks else name in self.built or not self.line_change(name))]
            got = self._probe(picked)
            for t in picked:                   # what `part approve` answers with the change (change_cli._answer_looks)
                name = t["item"]["name"]
                looks = [m for m in ((got.get(name) or {}).get("release_check") or {}).get("failures") or []
                         if m.startswith("verify: ")]
                if looks and (not self.picks or self._of_the_pick(t, looks) or self._bom_edited(t["item"], t["head"])):    # (another line's part:
                    # every question is the change's)
                    t["asked"] = {"looks": looks, "verify": list(t["item"].get("verify") or []), "rerun_clashes":
                                  list(RC.recorded_build(name, self.base).get("rerun_clashes") or [])}
            bad = self._holds(got)
            for t in picked if self.chosen_by and self.policy["approvers"] <= 1 else ():
                if not bad:                    # the choice is the approval
                    t["approved"] = True
                else:                          # like `part approve`: a version that fails the release check is not
                    # released; it waits as a held change and the choice is not counted
                    t["refused"] = {"by": self.chosen_by, "at": LG.now(), "reason": f"not applied: the chosen version "
                                    f"fails the release check ({bad}); the released version stays"}
        held = [t for t in todo.values() if t["dec"]["action"] == "hold" and not t.get("approved")]
        for t in held:                         # every proposal is copied before any shared file goes back to its head
            t["prop"] = self._propose(t)
        for t in held:                         # then the held files go back, before anything is released
            rows.append(self._hold(t))
        for land in lands:
            self._restore(land["files"])
        for name, t in todo.items():
            try:
                if t["dec"]["action"] != "hold":
                    rows.append(self._release(t["item"], t["fp"], t["changes"], t["dec"], base=t["head"]))
                elif t.get("approved"):
                    rows.append(self._release(t["item"], t["fp"], t["changes"], dict(t["dec"], action="pass"),
                                              base=t["head"], decision="approved", approved_by=[self.chosen_by],
                                              by=self.chosen_by, reason=f"chosen by {self.chosen_by}"))
            except FilesMoved:                 # an edit saved while it was recorded: classify the files again
                if tries + 1 < self.MOVED_TRIES:
                    rows += self._settle([t["item"]], tries + 1)
                else:                          # nothing recorded: the next writer settles what is on disk then
                    self.log(f"  change skip  {name:<28} its files kept changing while being recorded; not recorded now")
        return rows

    def _settle_sides(self, it, head, new=None, old=None):
        """A released part whose .SchLib / .PcbLib is still the head's, but whose build recipe or 3D model beside it is
        not (an edit outside ecadlib): Altium's own rebuild would ship that edit, and no fingerprint sees it. The
        released side files go back; the edited ones are kept in the blob store with an `overwritten` line.
        "Still the head's": the same bytes, or the same symbol / footprint and 3D model in the fingerprint `new` as in
        the head's `old`, so a re-saved .PcbLib (other bytes, same content) does not hide an edited recipe. Only a file
        this writer rewrote itself since begin() (librarian, resolve: it wrote its recipe anew) needs the same bytes;
        a writer that rebuilt nothing there (a publisher's settle, style apply, approve) never takes an edited recipe
        beside a re-saved file as released."""
        files = head.get("files") or {}
        drift = {}
        try:
            return self._settle_sides_of(it, head, files, drift, new, old)
        finally:                               # what a release of this part must copy (_snapshot_as)
            for r in files.values():
                f = Path(r["path"]) if Path(r["path"]).is_absolute() else self.base / r["path"]
                self.sides_seen[str(f.resolve())] = _sides_now(f)

    def _settle_sides_of(self, it, head, files, drift, new, old):
        for kind, r in files.items():
            f = Path(r["path"]) if Path(r["path"]).is_absolute() else self.base / r["path"]
            if not f.is_file():
                continue
            sha = LG.sha_bytes(f.read_bytes())
            same = sha == r.get("sha256")
            if not same and new is not None and kind in ("symbol", "footprint") and not self._rewrote(f, sha):
                if self._own_pair(it["name"], head, kind, f, sha):
                    continue                          # an ecadlib rebuild's own pair (a `rebuilt` line), as written
                if old is None:
                    old = self.ledger.fingerprint(head) or {}
                keys = ("symbol",) if kind == "symbol" else ("footprint", "model")
                same = bool(old) and all(old.get(k) == new.get(k) for k in keys)
            if same:
                drift.update(LG.side_drift(r, f))
        if not drift:
            return
        kept = {}
        for p in sorted(drift):
            f = Path(p)
            if f.is_file() and LG.own_file(f, self.base):
                rel = os.path.relpath(f, self.base).replace(os.sep, "/")
                kept[rel] = {"path": rel, "sha256": self.ledger.put_bytes(f.read_bytes())}
        names = ", ".join(sorted({Path(p).name for p in drift}))
        # only the side files: the library files may carry a change that settles
        LG.write_back({p: self.ledger.get_bytes(sha) for p, sha in drift.items()}, self.base)
        self.ledger.append({"event": "overwritten", "part": it["name"], "by": self.who(), "writer": self.writer,
                            "base": head.get("revision"), "digest": head.get("digest"), "files": kept,
                            "reason": f"{names} differed from released revision r{head.get('revision')} (edited outside "
                                      f"ecadlib; Altium's own rebuild makes the library from it): the released bytes "
                                      f"were put back"})
        self.log(f"  change fixed {it['name']:<28} {names} differed from the released revision "
                 f"r{head.get('revision')}: put back (the edit is kept: ecadlib part history)")

    @staticmethod
    def _holds(probed):
        """What holds the copies _probe checked -> "" when all pass, else the reasons."""
        return "; ".join(f"{n}: {', '.join(i.get('hold_reasons') or [])}" for n, i in probed.items() if i.get("status") == "held")

    def _probe(self, todo):
        """The release check on copies of these items ({item: ...} rows) as the writer left them -> {name: checked copy}.
        kicad_import parts (_manifest) have no plan fields to check and are left out."""
        from . import release_check as RC
        probe = [json.loads(json.dumps(t["item"], default=str)) for t in todo if not t["item"].get("_manifest")]
        if probe:
            RC.apply(probe, self.base, rules=self.rules, change_holds=False)
        return {i["name"]: i for i in probe}

    def _check_releases(self, todo):
        """A pass / warn change is released only when the changed version passes the release check, as `ecadlib part
        approve` requires: one that fails it (a .kicad_mod edited without its .PcbLib fails parity) would be a ledger
        head no publisher ships. It is held for approval instead (approving it runs the check again, with the hint).
        Not in observe mode: the workspace released that version itself."""
        if self.mode == "observe" or not todo:
            return
        got = self._probe(todo)
        for t in todo:
            chk = got.get(t["item"]["name"])
            if not chk or chk.get("status") != "held":
                continue
            why = f"fails the release check ({', '.join(chk.get('hold_reasons') or []) or 'held'})"
            t["dec"] = dict(t["dec"], action="hold", why=[why] + list(t["dec"].get("why") or []))
            t["rejected"] = self._rejected(t["item"]["name"], t["fp"])

    @_locked_step
    def restyle(self, before, after):
        """A restyle (ecadlib style apply, fp_tidy) may only change cosmetics. Each part's before -> after difference
        is classified; anything else is an ecadlib bug, so that part keeps its fields (action "refused"). The parts
        that passed then settle against their released revision like any write (mode gate: an earlier hand edit
        found there is held as a change, not blamed on the restyle). -> report rows"""
        rows, keep = [], []
        bmap = {i["name"]: i for i in before}
        for it in after:
            b = bmap.get(it["name"])
            if b is None or LG.content_of(b) == LG.content_of(it):
                continue
            ch = CD.diff(FP.of_item(b, self.base), FP.of_item(it, self.base))
            bad = [c for c in ch if c["class"] != "cosmetic"]
            if bad:
                LG.apply_content(it, LG.content_of(b))
                head = self.ledger.head(it["name"]) or {}
                rows.append({"part": it["name"], "action": "refused", "revision": head.get("revision"),
                             "summary": f"a restyle may only change cosmetics; this one changed {bad[0]['class']} "
                                        f"({bad[0]['text']}): not applied (an ecadlib bug, please report it)",
                             "changes": [{"class": c["class"], "text": c["text"]} for c in ch]})
            else:
                keep.append(it)
        mode, self.mode = self.mode, "gate"
        try:
            rows += self.settle(keep)
        finally:
            self.mode = mode
        for r in rows:
            if r["action"] == "refused":
                self.report.append(r)
                self.log(f"  change refused {r['part']:<28} {r['summary']}")
        return rows

    @_locked_step
    def baseline(self, items):
        """Revision 1 for every part that is released now (status ready / existing) and has no ledger head. A new part
        carrying the MPN of a released part that left the plan (the librarian renamed RES-0603-10k to RES-0402-10k
        after a BOM change) is compared with that part first: a difference the policy holds is held for a person
        (`ecadlib part approve` records its revision 1), so a rename never slips a changed part out unreviewed."""
        todo, lost = [], []
        for it in items:
            if released(it) and not self.ledger.head(it["name"]) and self._has_files(it):
                why = self.lost_history(it["name"], None if self._begun else it)
                if why and it["name"] not in self.adopt:
                    lost.append((it["name"], why))
                else:
                    todo.append((it, why))
        self._refuse_lost(lost)
        rows, heads = [], None
        names = {i["name"] for i in items}
        if self.mode != "observe":             # the status in plan.json is not proof (a hand-set "ready"): only a part
            got = self._probe([{"item": it} for it, why in todo if not why])   # that passes the release check now
            for it, why in todo:                                                # gets its revision 1
                chk = got.get(it["name"])
                if chk and chk.get("status") == "held":     # plan.json is left as it is (a publisher checks again)
                    self.log(f"  change skip  {it['name']:<28} not released: fails the release check "
                             f"({', '.join(chk.get('hold_reasons') or [])})")
            todo = [(it, why) for it, why in todo if why or (got.get(it["name"]) or {}).get("status") != "held"]
        for it, why in todo:
            fp = FP.of_item(it, self.base)
            if fp.get("notes"):                # an unreadable file is no released revision to keep
                continue
            from .altium_dblib_sync import readback_problems
            if readback_problems(it, self.base):   # a file holding another part's model: the writer refuses it, so
                continue                           # it is no revision 1 (the fixed file is the first release)
            if self.mode == "gate" and not why and not it.get("_manifest"):
                if heads is None:              # released parts no longer in the plan, by MPN
                    heads = self._retired_by_mpn(names)
                row = self._twin_hold(it, fp, heads)
                if row:
                    rows.append(row)
                    continue
            try:
                rows.append(self._release(it, fp, self.adopt_changes.get(it["name"], []) if why else [],
                                          {"action": "pass", "why": []}, decision="adopted" if why else "baseline",
                                          reason=self.adopt.get(it["name"]) or "first release",
                                          by=self.who() if why else None,
                                          min_rev=self.adopt_revision.get(it["name"]) if why else None))
            except FilesMoved:                 # edited while it was recorded: its revision 1 comes with the next writer
                self.log(f"  change skip  {it['name']:<28} its files changed while being recorded; not released now")
        self.report += rows
        for r in rows:
            if r["action"] == "hold":
                self.log(f"  change hold  {r['part']:<28} {r['summary']}")
        return rows

    def _retired_by_mpn(self, names):
        out = {}
        for part in self.ledger.parts():
            head = self.ledger.head(part)
            if part in names or not head:
                continue
            m = mpn_of((head.get("item") or {}).get("parameters"))
            if m:
                out.setdefault(m, []).append(head)
        return out

    def _twin_hold(self, it, fp, heads):
        """Hold a new part whose MPN a released part (not in the plan any more) has, when the policy holds the
        difference between them -> the report row, or None to release it as usual."""
        best = None
        for head in heads.get(mpn_of(it.get("parameters")), []):
            old = self.ledger.fingerprint(head)
            changes = CD.diff(old, fp) if old else []
            dec = decide(changes, self.policy, self.mode)
            if best is None or len(changes) < len(best[1]):
                best = (head, changes, dec)
        if not best or best[2]["action"] != "hold":
            return None
        head, changes, dec = best
        twin = {"part": head["part"], "revision": head["revision"]}
        dec = dict(dec, why=[f"a new part with the MPN of released {twin['part']} r{twin['revision']}, which left the "
                             f"plan: compared with it"] + dec["why"])
        t = {"item": it, "head": None, "fp": fp, "changes": changes, "dec": dec, "twin": twin,
             "rejected": self.ledger.rejected(it["name"], fp["hashes"]["digest"], fp)}
        prop = self._propose(t)
        it["change"] = held_block(prop, self.ledger)
        it["status"] = "held"                  # not released (no revision yet): publishers leave it out
        why = (f"{CHANGE_HOLD} new part with the MPN of released {twin['part']} r{twin['revision']} "
               f"({CD.summary(changes)}); a person approves it: ecadlib part show")
        it["hold_reasons"] = [h for h in it.get("hold_reasons") or [] if not h.startswith(CHANGE_HOLD)] + [why]
        return {"part": it["name"], "action": "hold", "revision": None, "twin": twin,
                "summary": f"new part with the MPN of released {twin['part']} r{twin['revision']}: {CD.summary(changes)}",
                "changes": [{"class": c["class"], "text": c["text"]} for c in changes], "rejected": bool(t["rejected"]),
                "why": dec["why"]}

    @_locked_step
    def retire(self, names, reason="no longer in the plan"):
        """A `retired` ledger line for each released part that left the plan (once; it is listed again if it comes back
        and leaves again). -> the parts recorded."""
        done = []
        for n in names:
            head = self.ledger.head(n)
            hist = self.ledger.history(n)
            if not head or (hist and hist[-1].get("event") == "retired"):
                continue
            self.ledger.append({"event": "retired", "part": n, "revision": head["revision"], "digest": head.get("digest"),
                                "writer": self.writer, "by": self.who(), "reason": reason})
            self.log(f"  change retired {n:<28} r{head['revision']} {reason}")
            done.append(n)
        return done

    def finish(self, items):
        return self.settle(items) + self.baseline(items)

    # ------------------------------------------------------------ helpers
    def _paths(self, item):
        return {str((self.base / p).resolve()) if not Path(p).is_absolute() else str(Path(p).resolve())
                for p in LG.item_files(item).values()}

    def _paths_of(self, entry):
        return {str((self.base / r["path"]).resolve()) if not Path(r["path"]).is_absolute() else str(Path(r["path"]).resolve())
                for r in (entry.get("files") or {}).values()}

    def released_lands(self, items):
        """{.PcbLib path, casefolded: [a footprint record of the land each release holds there, "by" its part]}, on the
        ledger's own copies: a held or rejected change, a revert and an edit by hand all end in that land, whatever the
        record of the last build says, so another part shares the file only for the same land (fp_share.pick)."""
        out = {}
        for it in items:
            head = self.ledger.head(it["name"]) or {}
            f, kmod = ((head.get("files") or {}).get(k) for k in ("footprint", "kicad_mod"))
            if f:
                blob = lambda r: str(self.ledger._blob(r["sha256"]).resolve()) if r else ""
                out.setdefault(str(self.base / f["path"]).casefold(), []).append(
                    {"by": it["name"], "source": (head.get("source") or {}).get("footprint"), "file": blob(f),
                     "kicad_mod": blob(kmod)})
        return out

    def build_held(self, part):
        """The digest of this part's last build when what is released is another one, else "": it was held and never released, or
        released and taken back since (`part revert`). librarian_state.json then describes that build while the files on disk are the
        released ones, so the two are never put together (review 2026-12-22: the next free click released the old pins under the new
        datasheet's name)."""
        lines, later = self.ledger.history(part), []
        while lines:
            e = lines.pop()
            if e.get("writer") in BUILDERS and (e.get("event") in (*LG.RELEASES, "rebuilt", "superseded") or
                                                e.get("event") == "hold" and e.get("built", True)):     # (no "built": an older ecadlib's line)
                break
            if e.get("event") in LG.RELEASES:
                later.insert(0, e)
        else:
            return ""
        out = e["event"] != "hold"
        if out and not any(x["event"] == "revert" for x in later):
            return ""
        if e["event"] == "superseded":                     # (built as the released revision again)
            e = next((x for x in reversed(lines) if x.get("event") in LG.RELEASES), e)
        its = self.ledger.digests(e)
        for x in later:
            now = self.ledger.digests(x)
            if x["event"] == "revert" or now & its:
                out = bool(now & its)
            elif out:                                      # (its style, or an edit by hand: still that build)
                its |= now
        return "" if out else e.get("digest")

    def line_change(self, part):
        """The change of the released revision that a corrected BOM line made and nobody has rejected, or None."""
        prop = self.open_change(part)
        return prop if prop and prop.get("edited") else None

    def open_change(self, part):
        """The change of the released revision that waits and nobody has rejected, or None."""
        head, prop = self.ledger.head(part), self.ledger.proposal(part)
        return prop if head and prop and not prop.get("rejected") and prop.get("base") == head.get("revision") else None

    def _rejected(self, part, fp):
        """The line with which somebody rejected this very change (ledger.rejected), or None. A person who picks what was rejected again takes
        that no back (review 2026-12-24: it stayed, and the footprint picked next went under the symbol that was to be replaced); your
        assistant's pick and a new build do not."""
        return None if self.chosen_by and part in self.built else self.ledger.rejected(part, fp["hashes"]["digest"], fp)

    def picks_kept(self, part, rec):
        """The picked halves of this build record that a new build of the part keeps (librarian) -> {half: its record}. The files on disk are the
        released ones, so of a pick that was never released the change's own files are put there first while it waits. Once somebody rejected it,
        the picks of the released part are kept in its place (review 2026-12-24: the next build gave the released drawing the name of the symbol
        that had been refused, and then had forgotten what the person had picked and released before)."""
        halves = {k: rec[k] for k in ("symbol", "footprint") if (rec.get(k) or {}).get("chosen")}
        held = self.build_held(part) if halves else ""
        if held:
            prop = self.open_change(part)
            if not prop or prop.get("digest") != held:
                return self.picks_out(part, rec)
            self.ledger.restore_files({k: r for k, r in (prop.get("files") or {}).items()
                                       if ("footprint" if k == "kicad_mod" else k) in halves}, self.base)
        self.picks |= {part} if halves else set()
        return halves

    def picks_out(self, part, rec):
        """The picked halves of the released part, as the record of another build of it carries them (released_picks) -> {half: its record}."""
        was, head = rec.get("released_picks") or {}, self.ledger.head(part)
        then = self.ledger.revision(part, was["revision"]) if was and head else None
        return {k: r for k, r in was["halves"].items() if self.same_half(then, head, k)} if then else {}

    def released_picks(self, part, rec):
        """What picks_out reads, for the record that takes this one's place: {"revision": the released one, "halves": those of it that
        somebody picked}, off the record where it describes the released part and as it carries it where not. None: there is none."""
        if self.build_held(part):
            return rec.get("released_picks")
        head, halves = self.ledger.head(part), {k: dict(rec[k]) for k in ("symbol", "footprint") if (rec.get(k) or {}).get("chosen")}
        if "footprint" in halves and rec.get("symbol"):
            halves["footprint"].setdefault("chosen_under", rec["symbol"].get("source"))         # (librarian.picked_under)
        return {"revision": head["revision"], "halves": halves} if head and halves else None

    def same_half(self, a, b, k):
        """True when two revisions (or a change that waits) have the same symbol / footprint (k): from one source, with the same pins / pads."""
        row = lambda e: ((self.ledger.fingerprint(e) or {}).get(k) or {}).get("pins" if k == "symbol" else "pads")       # (a pin map: other pins)
        return (a.get("source") or {}).get(k) == (b.get("source") or {}).get(k) and row(a) == row(b)

    @staticmethod
    def _of_the_pick(t, looks):
        """True when these are the questions about the footprint beside a picked symbol and the released part has another symbol: they are asked
        with the change, not of the released part (librarian.pick_waits)."""
        return all(PICK_ASKS.match(m.removeprefix("verify: ")) for m in looks) and \
            (t["item"].get("source") or {}).get("symbol") != (t["head"].get("source") or {}).get("symbol")

    def put_in_place(self, it, prop):
        """A waiting change's files and fields where the released ones are, for a pick that goes onto it (resolve):
        settle puts the released ones back unless the change is released, take_back does when the pick fails."""
        self.ledger.restore_files(prop.get("files"), self.base)
        LG.put_back(it, prop)

    def take_back(self, part):
        self._restore(self.ledger.head(part).get("files"))

    def _still_waits(self, it, head):
        """A part this run skipped whose last build is held: the released revision's fields go back beside its files, and
        the change waits on as it is."""
        edited, prop = self._bom_edited(it, head), self.ledger.proposal(it["name"])
        if prop and prop.get("base") == head.get("revision") and (prop.get("edited") or "") != edited:
            self.ledger.save_proposal(dict(prop, edited=edited))
        LG.put_back(it, head)

    def _line_moved_on(self, it, head):
        """A waiting change built from a corrected BOM line, once this run built the part from yet another line (put back,
        or corrected again): the change is of a line that is gone. An edit of the files by hand waits on."""
        edited, prop = self._bom_edited(it, head), self.ledger.proposal(it["name"])
        if not prop or prop.get("base") != head.get("revision") or not prop.get("edited") or prop["edited"] == edited:
            return
        if prop.get("writer") not in BUILDERS:
            self.ledger.save_proposal(dict(prop, edited=edited))
            return
        self.ledger.append({"event": "superseded", "part": it["name"], "digest": prop.get("digest"),
                            "revision": head.get("revision"), "writer": self.writer, "by": self.who(),
                            "reason": f"the BOM line it was built from ({prop['edited']}) is gone"})
        self.ledger.drop_proposal(it["name"])
        self.log(f"  change clear {it['name']:<28} the held change ({CD.summary(prop.get('changes') or [])}) is gone: "
                 f"the BOM line it was built from ({prop['edited']}) is")

    def _rating_of_before(self, it, old, new):
        """[the change] of a part without a part number to another rating than an earlier release of it stated, when the released description states
        none (change_diff._other_ratings): 16V, then no voltage, then 25V is another part as much as in one step."""
        said = lambda fp: str(((fp or {}).get("fields") or {}).get("Description") or "")
        if not old or any(str((fp.get("identity") or {}).get("mpn") or "").strip() for fp in (old, new)):
            return []
        now, had = CD.stated_ratings(said(new)), CD.stated_ratings(said(old))
        left = {u for u in now if now[u] and not had[u]}
        for e in reversed(self.ledger.releases(it["name"])[:-1]) if left else ():
            was = said(self.ledger.fingerprint(e))
            then = {u: v for u, v in CD.stated_ratings(was).items() if u in left and v}
            if any(v != now[u] for u, v in then.items()):
                return [{"class": "identity", "area": "fields", "what": "Description", "old": was, "new": said(new), "text": f"field Description changed from "
                         f"{was!r} (revision {e.get('revision')}) to {said(new)!r} (another rating, and no part number says which part it is)"}]
            left -= set(then)
        return []

    def _rating_put_back(self, it, head):
        """A waiting change of nothing but the rating a part without a part number is described with (change_diff._fields), once this run read
        the released one from the BOM line again: the change is of a line that is gone."""
        prop = self.ledger.proposal(it["name"]) if it["name"] in self.skipped or it["name"] in self.built else None
        if not prop or prop.get("base") != head.get("revision") or prop.get("writer") not in BUILDERS or not prop.get("changes") or \
                any((c.get("area"), c.get("what")) != ("fields", "Description") for c in prop["changes"]):
            return
        self.ledger.append({"event": "superseded", "part": it["name"], "digest": prop.get("digest"),
                            "revision": head.get("revision"), "writer": self.writer, "by": self.who(),
                            "reason": "its BOM line says the released rating again"})
        self.ledger.drop_proposal(it["name"])
        self.log(f"  change clear {it['name']:<28} the held change ({CD.summary(prop['changes'])}) is gone: its BOM line says the "
                 "released rating again")

    def _keep_head(self, it, head, lost, asks=()):
        """A rebuild of a released part that built no symbol / footprint at all: the released revision is kept (its files
        and plan fields back) with no held change. A half that is gone is no change anyone can approve (the release
        check holds a part without one); it only says this run could not build it again. asks: what its BOM line says
        against the released land (_line_asks): the part is held for that."""
        self._restore(head.get("files"))
        LG.put_back(it, head)
        it["verify"] = [*(it.get("verify") or []), *(a for a in asks if a not in (it.get("verify") or []))]
        if it.get("status") and not it.get("_manifest"):
            from . import release_check as RC
            RC.apply([it], self.base, rules=self.rules)
        self._mark_unchanged(it, head)
        self.log(f"  change keep  {it['name']:<28} r{head.get('revision')} kept: this run built no {' or '.join(lost)}")

    def _built_lines(self, part, head):
        """Every BOM line known to build this released revision: the one it was released from, and later ones a rebuild
        gave the same revision for (`rebuilt` lines: a cell written another way). Empty: an older ecadlib's revision."""
        if not head.get("built_from"):
            return []
        out = []
        for e in reversed(self.ledger.history(part)):
            if e.get("event") in LG.RELEASES:
                break
            if e.get("event") == "rebuilt" and e.get("built_from") and e.get("digest") == head.get("digest"):
                out.append(e["built_from"])
        return out + [head["built_from"]]

    def _bom_edited(self, it, head, words=False):
        """'SOT-23 -> SOT-323' when the BOM line this item was built from is not the released revision's (its part
        number, LCSC number, value, footprint or datasheet cell: librarian._fingerprint's), else ''. words: its
        description and manufacturer count too (WORDS; a revision an older ecadlib released kept neither)."""
        now = it.get("built_from")
        if not now:                            # no librarian run built it from a BOM line (a hand-made plan)
            return ""
        lines = self._built_lines(it["name"], head) or [line_of_head(it, head)]
        own = any(str((x.get("source") or {}).get("footprint") or "").startswith("local:") for x in (it, head))

        def other(w):
            return [k for k in now if (k not in WORDS or words and k in w) and not _same_cell(k, now[k], w.get(k), own)
                    and not _same_part_said(k, now, w)]
        if not all(other(w) for w in lines):
            return ""
        return ", ".join(f"{lines[-1].get(k) or 'empty'} -> {now[k] or 'empty'}" for k in other(lines[-1]))

    def _words_fit(self, it, head):
        """A line of which only WORDS were edited, on a run that could not reach KiCad's library: that it built nothing says
        nothing of the line. True when the line as it reads now contradicts nothing of the released part
        (librarian.line_clashes), so the released revision is kept until the library answers again."""
        from . import librarian as L, release_check as RC
        if not any(UNREACHED.search(str(t)) for t in (it.get("librarian") or {}).get("tried") or []):
            return False
        return not self._line_asks(it, head)

    def _line_asks(self, it, head):
        """What the BOM line, as it reads now, says against the released part, in the words of a run that does not build it
        again (librarian.line_clashes). A chip whose line names two sizes is built with neither: '805' beside the number of
        an 0603, which an older ecadlib did not read and released by the number."""
        from . import librarian as L, release_check as RC
        st, src = dict(RC.recorded_build(it["name"], self.base)), head.get("source") or {}
        item, ln, row, kind = L.given_before(it, st)
        st.update({k: dict(st.get(k) or {}, source=src.get(k)) for k in ("symbol", "footprint")}, verify=[])
        return L.line_clashes(st, item, ln, row, kind)

    def _hold_edited(self, it, head, lost, edited):
        """A released part whose BOM line was edited and which this run could not build again (no key, priced only, a
        read that failed): the released files are the old line's part, so they are not put back as this one's (audit
        2026-12-21 REL-4: a package corrected from SOT-23 to SOT-323 came back as the old SOT-23 land, ready). It is
        held as this run left it, its missing half open, so the next run or the app's AI read can build it; what was
        published before stays there."""
        it["verify"] = [*(it.get("verify") or []),
                        f"{BOM_EDITED}{edited}) and this run could not build the part again (no {' or '.join(lost)}): "
                        f"read its datasheet, or put the BOM line back; released r{head.get('revision')} is the old line's part"]
        if it.get("status") and not it.get("_manifest"):
            from . import release_check as RC
            RC.apply([it], self.base, rules=self.rules)
        self._mark_unchanged(it, head)
        self.log(f"  change hold  {it['name']:<28} the BOM line changed ({edited}) and this run built no {' or '.join(lost)}")

    def _note_rebuilt(self, it, head):
        """This writer rebuilt a released part as the released revision (the same fingerprint) in other bytes (a field
        the fingerprint does not read, such as the description), with its recipe: a `rebuilt` line records that pair,
        so a later run that does not rebuild the part knows the recipe beside it is ecadlib's own, not an edit made
        outside ecadlib (_own_pair). The released revision stays the one released."""
        if self.writer not in REBUILDERS:
            return
        files = {}
        for k, r in (head.get("files") or {}).items():
            f = Path(r["path"]) if Path(r["path"]).is_absolute() else self.base / r["path"]
            if not f.is_file():
                continue
            sha = LG.sha_bytes(f.read_bytes())
            if sha != r.get("sha256") and self._rewrote(f, sha):
                files[k] = {"path": r["path"], "sha256": sha, **_sides_now(f)}
        # an edited BOM line that builds the same revision (SOT-23 written SOT-23-3): its line too (_built_lines)
        line = {"built_from": it["built_from"]} if head.get("built_from") and self._bom_edited(it, head, words=True) else {}
        if not files and not line:
            return
        last = self._last_rebuilt(it["name"], head)
        if not line and last and all(last.get(k) == v for k, v in files.items()):
            return                                 # the same pair as recorded already: no new line every run
        self.ledger.append({"event": "rebuilt", "part": it["name"], "revision": head.get("revision"),
                            "digest": head.get("digest"), "writer": self.writer, "by": self.who(),
                            "files": dict(last or {}, **files), **line,
                            "reason": f"rebuilt as released r{head.get('revision')} "
                                      + ("from an edited BOM line" if line else "in other bytes")})

    def _last_rebuilt(self, part, head):
        """The files of the last `rebuilt` line of this released revision, or None."""
        for e in reversed(self.ledger.history(part)):
            if e.get("event") in LG.RELEASES:
                return None                        # a release after it: that pair is no longer this revision's
            if e.get("event") == "rebuilt" and e.get("revision") == head.get("revision") \
                    and e.get("digest") == head.get("digest"):
                return e.get("files") or {}
        return None

    def _own_pair(self, part, head, kind, f, sha):
        """File f (now sha) and the recipe and 3D models beside it are the pair an ecadlib rebuild of this released
        revision wrote (a `rebuilt` line), unchanged since."""
        rec = (self._last_rebuilt(part, head) or {}).get(kind)
        return bool(rec) and rec.get("sha256") == sha and not LG.side_drift(rec, f)

    def _rebuilt_as_head(self, it, head):
        """This writer rebuilt a released part and it came out as the released revision (the same fingerprint): a change
        this writer proposed earlier is no longer what it builds, so it is superseded (a change another writer or a
        hand edit proposed stays for a person)."""
        if self.writer not in REBUILDERS:
            return
        files = {(Path(r["path"]) if Path(r["path"]).is_absolute() else self.base / r["path"]).resolve(): r
                 for r in (head.get("files") or {}).values()}
        if it["name"] in self.skipped or not any(str(f) in self.written for f in files):
            return                             # not rebuilt by this run: nothing of it is this writer's
        prop = self.ledger.proposal(it["name"])
        if prop and prop.get("base") == head.get("revision") and prop.get("writer") == self.writer:
            self.ledger.append({"event": "superseded", "part": it["name"], "digest": prop.get("digest"),
                                "revision": head.get("revision"), "writer": self.writer, "by": self.who(),
                                "reason": f"rebuilt as released r{head.get('revision')} again"})
            self.ledger.drop_proposal(it["name"])
            self.log(f"  change clear {it['name']:<28} the held change ({CD.summary(prop.get('changes') or [])})"
                     f" is gone: rebuilt as released r{head.get('revision')}")

    def _picked_as_head(self, it, head):
        """A person picked the symbol / footprint that the released part has already (resolve): another one that waits in its place is off the
        table (review 2026-12-24: a yes for it later put that drawing out under the released one's name). Not where the change is decided with
        another part's (they share the file): it waits on for the two, since a yes for the other part would write that file."""
        prop = self.ledger.proposal(it["name"]) if self.halves and self.chosen_by and it["name"] in self.built else None
        if not prop or prop.get("base") != head.get("revision") or prop.get("writer") not in BUILDERS or \
                len(proposal_group(self.ledger, it["name"])) > 1:
            return
        if not all(self.same_half(prop, head, k) for k in self.halves):
            self.ledger.append({"event": "superseded", "part": it["name"], "digest": prop.get("digest"), "revision": head.get("revision"),
                                "writer": self.writer, "by": self.who(), "reason": f"picked the released {' and '.join(self.halves)} again"})
            self.ledger.drop_proposal(it["name"])

    def _mark_unchanged(self, it, head):
        prop = self.ledger.proposal(it["name"])
        if prop and prop.get("base") == head.get("revision"):
            it["change"] = held_block(prop, self.ledger)
            if prop.get("edited") and released(it) and not it.get("_manifest"):
                from . import release_check as RC      # its BOM line was corrected: held (release_check.change_hold)
                RC.apply([it], self.base, rules=self.rules)
        elif (it.get("change") or {}).get("state") == "held":
            it.pop("change", None)

    def _release(self, it, fp, changes, dec, base=None, decision=None, reason="", approved_by=None, event="release", by=None,
                 min_rev=None):
        files = self._snapshot_as(it, fp)
        prev = self.ledger.head(it["name"])
        rev = max((prev or {}).get("revision", 0) + 1, int(min_rev or 0))   # min_rev: an adopted part's next number
        entry = {"event": event, "part": it["name"], "revision": rev, "base": (prev or {}).get("revision"),
                 "writer": self.writer, "by": by or self.who(), "decision": decision or ("warn" if dec["action"] == "warn" else
                                                                                            "observed" if self.mode == "observe" else "pass"),
                 **{k: fp["hashes"][k] for k in ("eid", "gid", "mid", "cid", "digest")},
                 "fingerprint": self.ledger.put_json(fp), "files": files,
                 "item": LG.content_of(it), "changes": [{"class": c["class"], "text": c["text"]} for c in changes],
                 "classes": CD.counts(changes), "source": dict(it.get("source") or {}, ecadlib=__version__),
                 **({"built_from": dict(it["built_from"])} if it.get("built_from") else {}),
                 **({"approved_by": approved_by} if approved_by else {}), **({"reason": reason} if reason else {}),
                 **({"why": dec["why"]} if dec.get("why") else {})}
        rid = (it.get("a365") or {}).get("revision") if self.mode == "observe" else None
        if rid:                                # the workspace revision these files are (project check maps it back)
            entry["a365_revision"] = rid
        old = self.ledger.proposal(it["name"])     # before the line: a change that is released is not waiting any more
        self.ledger.append(entry)
        if old and event == "release" and (decision != "approved" or self.chosen_by):   # (`part approve` drops its own)
            self.ledger.append({"event": "superseded", "part": it["name"], "digest": old.get("digest"), "revision": rev,
                                "writer": self.writer, "by": entry["by"]})
            self.ledger.drop_proposal(it["name"])
        if dec["action"] == "warn" and changes:
            it["change"] = {"state": "released", "revision": rev, "decision": "warn", "summary": CD.summary(changes),
                            "changes": entry["changes"]}
        elif (it.get("change") or {}).get("state") == "held":
            it.pop("change", None)
        return {"part": it["name"], "action": "baseline" if entry["decision"] == "baseline" else dec["action"],
                "revision": rev, "summary": CD.summary(changes) if changes else reason or "released", "changes": entry["changes"]}

    def _snapshot_as(self, it, fp):
        """The item's files into the blob store, checked to be the files `fp` was taken from: fingerprinted again after
        the copy, and the files on disk still the copied bytes. An edit saved in between (a person's editor, another
        tool: no lock) raises FilesMoved, so a revision is never recorded with another file's change classes."""
        files = self.ledger.snapshot_files(it, self.base)
        again = FP.of_item(it, self.base)
        if again["hashes"]["digest"] != fp["hashes"]["digest"]:
            raise FilesMoved(it["name"])
        for r in files.values():
            f = Path(r["path"]) if Path(r["path"]).is_absolute() else self.base / r["path"]
            if not f.is_file() or LG.sha_bytes(f.read_bytes()) != r["sha256"]:
                raise FilesMoved(it["name"])
            copied = {"ecadbuild": r.get("ecadbuild"), "steps": r.get("steps") or {}}
            seen = self.sides_seen.get(str(f.resolve()))
            if _sides_now(f) != copied or (seen is not None and seen != copied):
                raise FilesMoved(it["name"])   # the recipe / a 3D model is not the one checked (or copied)
        return files

    def _propose(self, t):
        """Save the held version as the part's proposal (its files go to the blob store) -> the proposal."""
        it, head, fp, changes, dec = t["item"], t["head"], t["fp"], t["changes"], t["dec"]
        name, digest = it["name"], fp["hashes"]["digest"]
        base = head["revision"] if head else None          # None: a new part held against its MPN twin (baseline)
        prev = self.ledger.proposal(name)
        prev = prev if prev and prev.get("base") == base else None
        edited = self._bom_edited(it, head) if head else ""        # the change comes from a corrected BOM line
        if prev and name not in self.built:                        # (an edit of the released files says nothing of it)
            edited = prev.get("edited") or edited
        if prev and digest in self.ledger.digests(prev) and (prev.get("edited") or "") == edited and not (prev.get("rejected") and not t["rejected"]):
            if (self.chosen_by or self.writer == "resolve" or t.get("asked")) and prev.get("asked") != t.get("asked"):
                prev["asked"] = t.get("asked")                     # the same pick again: what is asked now
                self.ledger.save_proposal(prev)
            if t.get("refused"):
                self._refused(prev, t["refused"])
            return self._built_as(prev)
        chosen = self.chosen_by and not t.get("refused")    # a refused choice is not counted as an approval
        prop = {"part": name, "base": base, "digest": digest, "writer": self.writer, "by": self.who(),
                "at": LG.now(), "fingerprint": self.ledger.put_json(fp), "files": self.ledger.snapshot_files(it, self.base),
                "item": LG.content_of(it), "changes": changes, "classes": CD.counts(changes), "why": dec["why"],
                **({"edited": edited} if edited else {}),
                "approvals": [{"who": self.chosen_by, "key": _user_key(self.chosen_by), "when": LG.now(),
                               "comment": f"chose it ({self.writer})"}] if chosen else [],
                "rejected": t["rejected"] or None, "source": dict(it.get("source") or {}),
                **({"asked": t["asked"]} if t.get("asked") else {}),
                **({"built_from": dict(it["built_from"])} if it.get("built_from") else {}),
                "used_in": [p for p, *_ in LG.used_in(self.folder, name)], **({"twin": t["twin"]} if t.get("twin") else {})}
        self.ledger.save_proposal(prop)
        if not t["rejected"]:
            no = self.ledger.rejected(name, digest, fp)            # (a person picked it again: _rejected)
            self.ledger.append({"event": "hold", "part": name, "base": base, "digest": digest,
                                "writer": self.writer, "by": prop["by"], "classes": prop["classes"],
                                "changes": [{"class": c["class"], "text": c["text"]} for c in changes], "why": dec["why"],
                                **({"built": name in self.built} if self.writer in BUILDERS else {}),
                                **({"takes_back": no.get("at")} if no else {}),
                                **({"twin": t["twin"]} if t.get("twin") else {})})
        if t.get("refused"):
            self._refused(prop, t["refused"])
        return self._built_as(prop)

    def _built_as(self, prop):
        """The ledger says that this change is the part's last build (build_held), also when it was there before: another part that shares the file
        brought it, or somebody rejected it (review 2026-12-24: the next build took the pick for the released part's own)."""
        if self.writer in BUILDERS and prop["part"] in self.built and not self.build_held(prop["part"]):
            self.ledger.append({"event": "hold", "part": prop["part"], "base": prop["base"], "digest": prop["digest"], "writer": self.writer,
                                "by": self.who(), "why": "built again as the change that " + ("was rejected" if prop.get("rejected") else "waits"), "built": True})
        return prop

    def _refused(self, prop, refused):
        prop["refused"] = refused
        self.ledger.save_proposal(prop)
        self.ledger.append({"event": "refused", "part": prop["part"], "digest": prop["digest"], "by": refused["by"],
                            "base": prop["base"], "reason": refused["reason"], "writer": self.writer})

    def _hold(self, t):
        """Put the released version back (files and plan fields) and mark the item held."""
        it, head, changes, prop = t["item"], t["head"], t["changes"], t["prop"]
        name = it["name"]
        self._restore(head.get("files"))
        LG.put_back(it, head)
        if it.get("status") and not it.get("_manifest"):   # a status the release check gave the edited files is not
            from . import release_check as RC              # the released revision's: check what is back on disk
            RC.apply([it], self.base, rules=self.rules)
        it["change"] = held_block(prop, self.ledger)
        return {"part": name, "action": "hold", "revision": head["revision"], "summary": CD.summary(changes),
                "changes": [{"class": c["class"], "text": c["text"]} for c in changes],
                "rejected": bool(t["rejected"]), "why": t["dec"]["why"],
                **({"refused": t["refused"]["reason"]} if t.get("refused") else {})}


def mpn_of(params):
    """The MPN among a plan item's parameters ([{name, value}] or {name: value}), compared without case or spaces."""
    if isinstance(params, list):
        params = {p.get("name"): p.get("value") for p in params if isinstance(p, dict)}
    return "".join(FP.identity(params or {})["mpn"].split()).upper()


# ---------------------------------------------------------------- held changes: what a person decides on
def proposal_group(lg, part):
    """The held proposal of `part` and every other proposal that shares one of its files (decided together)."""
    props = {p["part"]: p for p in lg.proposals()}
    if part not in props:
        raise ChangeError(f"{part}: no held change (see `ecadlib part status`)")
    files = lambda p: {r["path"] for r in (p.get("files") or {}).values()} | {r["path"] for r in
                                                                               ((lg.head(p["part"]) or {}).get("files") or {}).values()}
    group, seen = [part], files(props[part])
    grew = True
    while grew:
        grew = False
        for n, p in props.items():
            if n not in group and files(p) & seen:
                group.append(n)
                seen |= files(p)
                grew = True
    return [props[n] for n in group]


def review_digest(lg, part, group=None):
    """What a person reviews and approves: the proposal's digest, or for parts decided together (a shared file) one
    digest over all of their proposals. `part show` prints it, `part approve --digest` and the web UI send it back,
    so an approval never applies to a proposal that changed after it was read."""
    group = group or proposal_group(lg, part)
    if len(group) == 1:
        return group[0]["digest"]
    return LG.sha_bytes("\n".join(sorted(f"{p['part']}:{p.get('base')}:{p['digest']}" for p in group)).encode())


def asked_of(prop):
    """What the release check asks of a footprint or symbol a person or an assistant picked for a released part and that waits as
    this change (the BOM line contradicts it): approving the change answers it (change_cli._answer_looks). -> the texts"""
    return [str(m).removeprefix("verify: ") for m in (prop.get("asked") or {}).get("looks") or []]


def asked_with(group, part):
    """Every question that approving `part` answers: its own first, then those of the parts decided together with it (they
    share a file), each with that part's name, so none is answered unseen. -> the texts"""
    return [m if p.get("part") == part else f"{p['part']}: {m}" for p in sorted(group, key=lambda p: p.get("part") != part)
            for m in asked_of(p)]


def held_block(prop, lg=None):
    """The `change` block a plan item carries while a change to it is held (with lg: the review digest too)."""
    ch = prop.get("changes") or []
    digest, group = prop.get("digest"), [prop]
    if lg is not None:
        try:
            group = proposal_group(lg, prop["part"])
            digest = review_digest(lg, prop["part"], group)
        except ChangeError:
            pass
    me = prop.get("part")
    asked, others = asked_with(group, me), [p["part"] for p in group if p.get("part") != me]
    return {"state": "held", "base": prop.get("base"), "summary": CD.summary(ch), "classes": prop.get("classes") or CD.counts(ch),
            "changes": [{"class": c["class"], "text": c["text"]} for c in ch], "writer": prop.get("writer"),
            "proposed_at": prop.get("at"), "approvals": [a.get("who") for a in prop.get("approvals") or []],
            **({"digest": digest} if digest else {}),
            **({"twin": prop["twin"]} if prop.get("twin") else {}),
            **({"rejected_by": prop["rejected"].get("by")} if prop.get("rejected") else {}),
            **({"refused": prop["refused"].get("reason")} if prop.get("refused") else {}),
            **({"asked": asked} if asked else {}), **({"with": others} if others else {}),
            **({"used_in": prop["used_in"]} if prop.get("used_in") else {})}


# ---------------------------------------------------------------- plan helpers
def read_plan(folder):
    f = lib_folder(folder) / "plan.json"
    if not f.is_file():
        return []
    try:
        items = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return []
    from .kicad_export import check_plan           # whole JSON that is no plan (null, {}, another file's content):
    check_plan(items, f, names_only=True)          # PlanError in plain words, not an internal error further on
    return items


def write_plan(plan, items, rules=None):
    """Write plan.json from items a change-control step read earlier (it holds the library lock, not the plan lock, while
    it works): the web UI's Approvals or `ecadlib approve` may have recorded a decision meanwhile. Under the plan lock
    (taken second: the lock order in fsutil) those decisions are kept and such a part's status re-checked
    (librarian.save_plan). The kicad_import parts library_items adds (_manifest) stay out."""
    from .librarian import save_plan
    save_plan(Path(plan), items, rules=rules, keep=lambda i: not i.get("_manifest"))


def publish_guard(plan, items, target, rules=None, user=None, log=None, base=None, save=True):
    """Before a publisher writes anything: settle changes made since the last writer (hand edits), record first
    releases, and say per item whether its head may be published. -> {name: None | reason}. The plan file is
    rewritten when settling changed an item (a held hand edit put the released version back). log: where the settle
    rows go ("change hold PART what changed"); default stderr, so no publisher puts a released file back silently."""
    plan = Path(plan)
    folder = plan.parent if plan.suffix.lower() == ".json" else plan
    before = json.dumps(items, sort_keys=True, default=str)
    held_out.check_own_plan(plan, items, base or folder)
    if log is None:
        def log(m, *a, **k):
            import sys
            held = next((n for n in names if m.startswith(f"  change hold  {n:<28} ")), None)
            kept = any(i["name"] == held and released(i) for i in items)       # (not a part whose BOM line was corrected)
            print(m + (f"\n    held for approval; {'the released revision is' if kept else 'nothing of it is'} published "
                       f"({part_cmd('show', plan, held)})" if held else ""), file=sys.stderr)
        names = [it["name"] for it in items]
    from .kicad_export import unnamed           # a held part without a name (a BOM row that names nothing): in no library
    for _, said in unnamed(items, plan):
        log(f"  {said}")
    named = lambda it: str(it["name"]).strip()
    g = Guard(folder, "hand-edit", rules=rules, user=user, log=log, base=base or folder)
    try:                                       # under the library lock: parallel publishers settle one at a time
        g.hold_lock()
        # a part whose release history cannot be trusted (a ledger merged from two branches, cut back) is refused on
        # its own: it is left out of this run (not settled, not published) and the rest of the library goes (R-FX17-5).
        # Only a part with release lines, where head() would refuse: one whose lines are all gone is a lost history
        # (begin / baseline refuse it, with `part adopt` as the way out)
        damaged = {it["name"]: why for it in items if g.ledger.releases(it["name"])
                   for why in [g.ledger.trouble(it["name"])] if why}
        # two parts with one name: the ledger keys by name, so settling the second would read it
        # as a hand edit of the first and write it over the first in plan.json. Only the first is settled; the
        # publisher refuses the others by name as it always has (nothing is rewritten)
        seen, dups = set(), set()
        for it in items:
            if it["name"] in seen:
                dups.add(id(it))
            seen.add(it["name"])
        work = [it for it in items if it["name"] not in damaged and named(it)]
        g.finish([it for it in work if id(it) not in dups])
        if save and plan.suffix.lower() == ".json" and json.dumps(items, sort_keys=True, default=str) != before:
            write_plan(plan, items, rules=rules)
        out = {}
        for it in filter(named, items):
            if it["name"] in damaged:
                out[it["name"]] = f"refused: {damaged[it['name']]}"
                log(f"  change refuse {it['name']:<28} its ledger history is damaged, so it is not published: "
                    f"{damaged[it['name']]}")
                continue
            head = g.ledger.head(it["name"])
            out[it["name"]] = None if head else ("not released yet" + (f" (status {it.get('status')})" if it.get("status") else ""))
        items[:] = work                        # what the publisher goes on with
    finally:
        g.close()
    return out, g


def preview_unsettled(folder, items, rules=None):
    """Read-only (previews and dry runs, which must not write): mark every released part whose files or fields on disk
    differ from its ledger head in a way the [change] policy holds as it will be after the next writer settles it:
    status held, with a "change control:" reason (the released revision is what a real publish sends). Nothing is
    written to the ledger, the plan or the files. -> {part: summary} of the parts marked."""
    folder = Path(folder)
    lg = LG.Ledger(folder)
    pol = policy(rules, folder)
    out = {}
    for it in items:
        head = lg.head(it.get("name")) if isinstance(it, dict) and it.get("name") else None
        if not head or not released(it):
            continue
        try:
            new = FP.of_item(it, folder)
            if new["hashes"]["digest"] == head.get("digest"):
                continue
            old = lg.fingerprint(head)
            changes = CD.diff(old, new, (head.get("source"), it.get("source"))) if old else []
        except Exception as e:                 # unreadable now: a real publish would hold it
            changes = [{"class": "electrical", "text": f"unreadable ({type(e).__name__})"}]
        if changes and decide(changes, pol)["action"] == "hold":
            out[it["name"]] = CD.summary(changes)
            it["status"] = "held"
            it["hold_reasons"] = list(it.get("hold_reasons") or []) + [
                f"{CHANGE_HOLD} an edit not yet settled ({out[it['name']]}) will be held for approval; the released "
                f"revision r{head['revision']} is what a publish sends"]
    return out


def settled_plan(plan, target, rules=None, log=None):
    """The plan's items for a publisher that reads plan.json (kicad-dblib, export-parts, exporter plugins), after
    publish_guard: a hand edit since the last writer is settled (a held one puts the released files and fields back),
    so what goes out is the released revision, as kicad-export ships it. Call it inside publishing(the plan's folder)
    and read the part files under the same lock. A part waiting for `ecadlib part approve` with no released revision
    keeps status held."""
    plan = Path(plan)
    items = json.loads(plan.read_text(encoding="utf-8"))
    from .kicad_export import check_plan
    check_plan(items, plan, names_only=True)   # PlanError: some other JSON file, an entry that is no part
    publish_guard(plan, items, target, rules=rules, log=log)
    return items


def same_content(lg, head, item, path, data, base):
    """Bytes `data` of the part's library file `path` hold what its ledger head released, in other bytes (a re-save):
    a .kicad_mod with the same footprint and 3D model; a .SchLib / .PcbLib whose symbol, or footprint and 3D model,
    fingerprint as the head's (the test _settle_sides uses)."""
    import tempfile
    path = Path(path)
    try:
        if path.suffix.lower() == ".kicad_mod":
            kept = lg.get_bytes(next(r["sha256"] for r in (head.get("files") or {}).values()
                                     if (Path(r["path"]) if Path(r["path"]).is_absolute() else Path(base) / r["path"]).resolve()
                                     == path.resolve()))
            return FP.kicad_footprint(kept.decode("utf-8")) == FP.kicad_footprint(data.decode("utf-8"))
        kind = {".schlib": "symbol", ".pcblib": "footprint"}.get(path.suffix.lower())
        if not kind:
            return False
        old = lg.fingerprint(head) or {}
        with tempfile.TemporaryDirectory(prefix="ecadlib-same-") as d:
            f = Path(d) / path.name
            f.write_bytes(data)
            probe = json.loads(json.dumps(item, default=str))
            probe[kind] = dict(probe.get(kind) or {}, file=str(f))
            new = FP.of_item(probe, base)
    except Exception:
        return False
    keys = ("symbol",) if kind == "symbol" else ("footprint", "model")
    if not (bool(old) and all(old.get(k) == new.get(k) for k in keys)):
        return False
    # a .SchLib also carries the part's identity (MPN, Value, Manufacturer ... as parameters). Since fingerprint
    # schema 8 the symbol half records them (symbol "file": the gate holds another MPN or maker and makes any other
    # edit a new revision, so it is settled by the next run); a head whose snapshot cannot be read again has none, so
    # they are still compared with the released copy's
    # here, or another MPN / value would ship under the released revision (full review 2026-11-10)
    return kind != "symbol" or _same_fields(lg, head, item, path, data, base)


def _same_fields(lg, head, item, path, data, base):
    """The symbol's own parameters in `data` (all but the free-text Description) are those of the head's stored copy
    of `path`. True when that copy
    cannot be read (nothing to compare with: the fingerprint test alone decides, as before)."""
    import tempfile
    ref = (item.get("symbol") or {}).get("ref")
    try:
        kept = lg.get_bytes(next(r["sha256"] for r in (head.get("files") or {}).values()
                                 if (Path(r["path"]) if Path(r["path"]).is_absolute() else Path(base) / r["path"]).resolve()
                                 == Path(path).resolve()))
    except (StopIteration, OSError, KeyError, ValueError):
        return True
    with tempfile.TemporaryDirectory(prefix="ecadlib-same-") as d:
        got = []
        for i, b in enumerate((kept, data)):
            f = Path(d) / f"{i}" / Path(path).name
            f.parent.mkdir()
            f.write_bytes(b)
            try:                               # the free-text Description may be reworded by a re-save (a shared
                got.append({k: v for k, v in FP.schlib(f, ref)[1].items() if k != "Description"})   # Resistor symbol)
            except Exception:
                return i == 0                  # the released copy unreadable: nothing to compare; the new one: not a re-save
    return got[0] == got[1]


def released_bytes(lg, item, path, base, data=None):
    """What a publisher ships of a released part's library file `path`: publish_guard settled the library (a held edit
    was put back), but an editor saving afterwards takes no lock. -> (bytes, head): the bytes on disk (data, when
    the caller read them already) and None when they are the head's or a re-save of them (same_content); else the
    head's own copy from the blob store and the head, so the caller warns that an edit saved meanwhile was not
    shipped (the next writer settles it). Raises FileNotFoundError when that copy is missing (nothing to ship: the
    edit is not shipped either). A held part, or a file the head does not record, is shipped as it is."""
    path = Path(path)
    data = path.read_bytes() if data is None else data
    head = lg.head(item["name"]) if item.get("status") != "held" else None
    for r in ((head or {}).get("files") or {}).values():
        p = Path(r["path"]) if Path(r["path"]).is_absolute() else Path(base) / r["path"]
        if p.resolve() == path.resolve() and LG.sha_bytes(data) != r.get("sha256"):
            if same_content(lg, head, item, path, data, base):
                return data, None
            return lg.get_bytes(r["sha256"]), head
    return data, None


def publishing(folder):
    """The library lock for one publisher run (a context manager). A publisher holds it from publish_guard through
    reading or copying the part files to record_publish, so another writer's change can never be shipped (and
    recorded as published) between the settle step and the read; both steps take the same lock again inside."""
    return LG.locked(lib_folder(folder))


def record_publish(folder, items, target, ok=lambda it: True, by=None, detail=None):
    """A `publish` ledger line per item that went to `target` (its head revision)."""
    with LG.locked(lib_folder(folder)):
        return _record_publish(folder, items, target, ok, by, detail)


def _record_publish(folder, items, target, ok, by, detail):
    lg = LG.Ledger(lib_folder(folder))
    n = 0
    for it in items:
        head = lg.head(it["name"])
        if not head or not ok(it):
            continue
        last = lg.published(it["name"], target)
        d = detail(it) if detail else None
        if last and last.get("revision") == head["revision"] and last.get("digest") == head.get("digest") and not (
                (d or {}).get("ksym") and not (last.get("detail") or {}).get("ksym")):   # (a KiCad baseline not yet kept)
            continue
        lg.append({"event": "publish", "part": it["name"], "target": target, "revision": head["revision"],
                   "digest": head.get("digest"), "by": by or "", **({"detail": d} if detail else {})})
        n += 1
    return n


def manifest_items(mdir):
    """The parts of a kicad_import folder (no plan.json) as plan-like items: one per conversion spec, named by its MPN or
    its file name, with the SchLib / PcbLib the manifest lists (paths relative to the folder)."""
    mdir = Path(mdir)
    try:
        man = json.loads((mdir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    by = {}
    for key, e in sorted((man.get("entries") or {}).items()):
        spec = e.get("spec") or {}
        k = json.dumps(spec, sort_keys=True)
        it = by.setdefault(k, {"name": None, "status": "ready", "symbol": {"ref": None, "file": None},
                               "footprint": {"ref": None, "file": None}, "parameters": {}})
        half = "footprint" if e.get("kind") == "footprint" else "symbol"
        it[half]["file"] = e.get("output")
        it[half]["kicad_ref"] = e.get("kicad_ref")
        it["name"] = spec.get("mpn") or it["name"] or Path(e.get("output") or key).stem
    names, out = set(), []
    for it in by.values():                    # two specs with the same MPN stay two parts
        n, i = it["name"], 2
        while it["name"] in names:
            it["name"] = f"{n}~{i}"; i += 1
        names.add(it["name"])
        out.append(it)
    return out


def library_items(folder):
    """Every part change control guards in a library folder: the plan's items, then the parts of a kicad_import
    manifest there (<folder>/manifest.json or <folder>/models/manifest.json) whose files no plan item uses, marked
    "_manifest" (write_plan leaves them out). Their file paths are made relative to the folder."""
    import os
    folder = lib_folder(folder)
    plan = read_plan(folder)
    res = lambda p: str((folder / p).resolve())
    used = {res(p) for it in plan for p in LG.item_files(it).values()}
    names = {it["name"] for it in plan}
    extra = []
    for md in (folder, folder / "models"):
        if not (md / "manifest.json").is_file():
            continue
        for it in manifest_items(md):
            for h in ("symbol", "footprint"):
                if it[h].get("file"):
                    it[h]["file"] = os.path.relpath(md / it[h]["file"], folder).replace(os.sep, "/")
            if any(res(p) in used for p in LG.item_files(it).values()):
                continue
            n, k = it["name"], 2
            while it["name"] in names:
                it["name"] = f"{n}~{k}"; k += 1
            names.add(it["name"])
            it["_manifest"] = True
            extra.append(it)
    return plan, extra


def guarded_rewrite(manifest, writer, fn, rules=None, user=None, log=None):
    """Run fn() (it rewrites files a kicad_import manifest lists: upstream --update, upkeep --apply) under the gate.
    The library is the plan.json next to the manifest (or one folder up: <plan dir>/models/manifest.json), else the
    manifest's folder itself; library_items() lists what is guarded. A held part's files go back to the released
    revision and its manifest entries too, so the upstream check keeps reporting the change; the proposal carries the
    new entries for `ecadlib part approve`. -> (fn's result, {path: "held: ..."} for held files, gate rows)"""
    mpath = Path(manifest)
    mdir = mpath.parent
    plan = next((d / "plan.json" for d in (mdir, mdir.parent) if (d / "plan.json").is_file()), None)
    folder = plan.parent if plan else mdir
    items, extra = library_items(folder)
    old_man = json.loads(mpath.read_text(encoding="utf-8")) if mpath.is_file() else {"entries": {}}
    g = Guard(folder, writer, rules=rules, user=user, log=log)
    try:
        return _guarded_rewrite(g, fn, mpath, mdir, plan, folder, items, extra, old_man)
    finally:
        g.close()


def _guarded_rewrite(g, fn, mpath, mdir, plan, folder, items, extra, old_man):
    g.begin(items + extra)
    res = fn()
    _, fresh = library_items(folder)           # a reconversion may add entries; names are stable
    fresh = {i["name"]: i for i in fresh}
    extra = [fresh.pop(i["name"], i) for i in extra] + list(fresh.values())
    rows = g.settle(items + extra)
    g.baseline(items + extra)
    every = items + extra
    held = {}
    for r in rows:
        if r["action"] != "hold":
            continue
        it = next(i for i in every if i["name"] == r["part"])
        for p in g._paths(it):
            held[p] = (f"held: change to released {r['part']} r{r['revision']} ({r['summary']}); "
                       + part_cmd("show", plan or folder, r["part"]))
    if held and mpath.is_file():               # the manifest goes back for the held files: still "changed" upstream
        man = json.loads(mpath.read_text(encoding="utf-8"))
        for r in rows:                         # an approval writes the new entries (ecadlib part approve)
            prop = g.ledger.proposal(r["part"]) if r["action"] == "hold" else None
            if prop is not None:
                mine = g._paths(next(i for i in every if i["name"] == r["part"]))
                prop["manifest"] = {"path": os.path.relpath(mpath, folder).replace(os.sep, "/"),
                                    "entries": {k: e for k, e in man.get("entries", {}).items()
                                                if str((mdir / (e.get("output") or "")).resolve()) in mine}}
                g.ledger.save_proposal(prop)
        for key, e in list(man.get("entries", {}).items()):
            if str((mdir / (e.get("output") or "")).resolve()) in held:
                if key in old_man.get("entries", {}):
                    man["entries"][key] = old_man["entries"][key]
                else:
                    man["entries"].pop(key)
        from .upstream import save_manifest
        save_manifest(mpath, man)
    if plan:
        write_plan(plan, items)
    return res, held, rows


def project_key(folder, path):
    """How a project / BOM is named in library.usage.json: its path relative to the library folder (posix slashes),
    so the index stays the same when the library is cloned elsewhere; absolute only across Windows drives."""
    import os
    p = Path(path).resolve()
    try:
        rel = os.path.relpath(p, Path(folder).resolve())
    except ValueError:                         # another drive on Windows
        return p.as_posix()
    return Path(rel).as_posix()


PLAN_ID = "plan_id.json"                       # <plan folder>/.ecadlib/plan_id.json: {"id", "folder"}


def is_plan_id(w):
    import re
    return bool(re.fullmatch(r"plan-[0-9a-f]{32}", str(w or "")))


def _read_plan_id(folder):
    try:
        d = json.loads((Path(folder) / LG.STORE / PLAN_ID).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    return (d.get("id"), d.get("folder")) if isinstance(d, dict) and is_plan_id(d.get("id")) else (None, None)


def plan_id(folder, create=True, renew=False):
    """The plan folder's own id (R-FX15-2): how a shared publish target (a DbLib folder, an Altium 365 workspace, a
    KiCad output folder) records which plan folder released what. It is made once and kept in the plan folder, so the
    plan stays itself when its folder is renamed, the target is moved, or it is reached by another path (a clone, a
    Windows share on another drive). A copy of a plan folder whose original is still where the id was made gets an id
    of its own (two folders, two plans). The folder recorded with the id follows the plan when it moves (the recorded
    one is gone, or holds another plan): a copy made after a rename is still told from its original (R-FX18-1).
    create=False: None when the folder has none yet, and nothing is written. renew: a new id (target_plan_id: the
    folder is a copy of a plan a target saw elsewhere)."""
    import uuid
    folder = Path(folder)
    pid, made_in = _read_plan_id(folder)
    moved = False
    if pid and made_in and not renew:
        try:
            orig = Path(made_in)
            if not orig.is_dir():                # the plan folder was renamed or moved (or reached from elsewhere)
                moved = True
            elif not os.path.samefile(orig, folder):
                if _read_plan_id(orig)[0] == pid:    # its original is still there: this is a copy
                    pid = None
                else:                            # another plan (or none) at the old place now: this one moved
                    moved = True
        except OSError:
            pass
    if renew:
        pid = None
    if pid and moved and create:
        try:
            from .fsutil import write_text_atomic
            write_text_atomic(folder / LG.STORE / PLAN_ID,
                              json.dumps({"id": pid, "folder": str(folder.resolve())}, indent=1) + "\n")
        except OSError:                          # a read-only plan folder: still this plan
            pass
    if pid or not create:
        return pid
    pid = f"plan-{uuid.uuid4().hex}"
    from .fsutil import write_text_atomic
    (folder / LG.STORE).mkdir(parents=True, exist_ok=True)
    write_text_atomic(folder / LG.STORE / PLAN_ID,
                      json.dumps({"id": pid, "folder": str(folder.resolve())}, indent=1) + "\n")
    return pid


def target_plan_id(folder, seen_at, create=True):
    """plan_id(folder) as a shared target sees it: when the target last saw that id at another folder that is still
    there and still holds it, two live folders hold one id (renamed and copied before either published here): this
    one, arriving from elsewhere, is the copy and gets an id of its own (written unless create=False: a dry run uses
    one for this run only), so its changes wait for the original's sign-off (R-FX18-1). seen_at: the places the
    target recorded for the id ([Path])."""
    import uuid
    pid = plan_id(folder, create)
    if not pid:
        return pid
    for p in seen_at:
        try:
            if plan_at(p, pid) is not None and not os.path.samefile(p, folder):
                return plan_id(folder, renew=True) if create else f"plan-{uuid.uuid4().hex}"
        except OSError:
            continue
    return pid


def plan_at(path, pid=None):
    """The plan folder at `path` when it is there (and is plan `pid`, when given), else None: a writer of a shared
    target whose folder is gone (deleted, or renamed / moved and not synced since) is stale."""
    try:
        f = Path(path)
        if not f.is_dir():
            return None
        if pid and is_plan_id(pid):
            return f if _read_plan_id(f)[0] == pid else None
        return f if (LG.Ledger(f).exists() or (f / "plan.json").is_file()) else None
    except OSError:
        return None


def heads_agree(lg_a, head_a, lg_b, head_b, kinds=("symbols", "footprints"), identity=False):
    """Two plan folders released the same drawings (kinds: "symbols" / "footprints", as altium365.model_digest compares
    them) and, with identity, the same MPN, manufacturer and value: a shared target may carry one plan's release for
    the other's. False when either head or fingerprint is missing."""
    from .altium365 import model_digest
    if not (lg_a and head_a and lg_b and head_b):
        return False
    for k in kinds:
        a, b = model_digest(lg_a, head_a, k), model_digest(lg_b, head_b, k)
        if not a or a != b:
            return False
    if identity:
        ia, ib = (lg_a.fingerprint(head_a) or {}).get("identity"), (lg_b.fingerprint(head_b) or {}).get("identity")
        key = lambda i: (str(i.get("mpn") or "").casefold(), str(i.get("manufacturer") or "").casefold(),
                         i.get("value_num"), str(i.get("value_unit") or ""))
        if not (ia and ib and key(ia) == key(ib)):
            return False
    return True


def seen_at(plan_folder, rel_to):
    """Where a shared target records a plan folder was last seen: {"path": relative to the target (the same when the
    target and the plans are cloned or shared together), "abs": the resolved path (the same when the target moves
    alone, R-FX18-2)}."""
    return {"path": project_key(rel_to, plan_folder), "abs": Path(plan_folder).resolve().as_posix()}


def seen_places(rec, rel_to):
    """The places a target's record {"path", "abs"} names ([Path], the relative one first)."""
    out = []
    for h in ((rec or {}).get("path"), (rec or {}).get("abs")):
        if h and isinstance(h, str):
            p = Path(h) if Path(h).is_absolute() else Path(rel_to) / h
            if p not in out:
                out.append(p)
    return out


def found_at(rec, rel_to, pid):
    """The plan folder `pid` at one of the places rec names, or None: a plan is gone only when no recorded place
    holds it (the target, or the plan folders, may have moved since)."""
    for p in seen_places(rec, rel_to):
        f = plan_at(p, pid)
        if f is not None:
            return f
    return None


def was_here(rec, rel_to, plan_folder, pid):
    """rec names plan_folder itself, which no longer holds plan `pid` (made again, or copied with what it published)."""
    for p in seen_places(rec, rel_to):
        try:
            if os.path.samefile(p, plan_folder) and plan_at(p, pid) is None:
                return True
        except OSError:
            continue
    return False


class Claims:
    """Which plan folders (CG.plan_id) released what into a target shared by several, kept in a JSON file: {"claims":
    {key: [plan id]}, "plans": {plan id: {"path": where it was last seen, relative to `rel_to`, "abs": and resolved}}}. A target with no
    state of its own (an Altium 365 workspace) keeps it next to the plan folders (publishers_file); an output folder
    keeps it inside. A claim of a plan whose folder is gone is stale: it is named, and forget() drops it."""

    def __init__(self, path, rel_to, section=None):
        self.path, self.rel_to, self.section = Path(path), Path(rel_to), section
        # a file that is there and cannot be read is refused, not read as "nobody wrote anything here" (X9): the next
        # plan would replace another plan's library
        from .fsutil import read_state
        what = "ecadlib's record of which plan folder wrote what here"
        self.raw = read_state(self.path, what) if self.path.is_file() else {}
        d = (self.raw.get(section) if section else self.raw) or {}
        if not isinstance(d, dict) or any(not isinstance(d.get(k) or {}, dict) for k in ("claims", "plans")):
            from .fsutil import StateError
            raise StateError(f"{self.path}: not {what} (its claims or plans are not a JSON object)")
        self.claims = {k: list(v) for k, v in (d.get("claims") or {}).items() if isinstance(v, list)}
        self.plans = {k: dict(v) for k, v in (d.get("plans") or {}).items() if isinstance(v, dict)}

    def places(self, pid):
        """Where plan pid was last seen ([Path]), for target_plan_id."""
        return seen_places(self.plans.get(pid), self.rel_to)

    def me(self, plan_folder, create=True):
        """This plan folder's id here (target_plan_id): a second live folder with the id the claims last saw
        elsewhere is a copy, with an id of its own."""
        pid = plan_id(plan_folder, create)
        return target_plan_id(plan_folder, self.places(pid), create) if pid else pid

    def label(self, pid):
        return (self.plans.get(pid) or {}).get("path") or pid

    def folder(self, pid):
        return found_at(self.plans.get(pid), self.rel_to, pid)

    def is_me(self, pid, me, plan_folder=None):
        """pid is this plan: its id, or a claim last seen at this very folder that no longer holds that id (the folder
        was made again, or copied with what it published: a copy's own id, CG.plan_id)."""
        if pid == me:
            return True
        return plan_folder is not None and was_here(self.plans.get(pid), self.rel_to, plan_folder, pid)

    def others(self, key, me, plan_folder=None):
        """(the other plans' folders that claim key {id: folder}, [ids of those whose folder is gone])."""
        live, gone = {}, []
        for pid in self.claims.get(key) or []:
            if self.is_me(pid, me, plan_folder):
                continue
            f = self.folder(pid)
            if f is None:
                gone.append(pid)
            else:
                live[pid] = f
        return live, gone

    def claim(self, keys, me, plan_folder):
        for k in keys:
            if me not in self.claims.setdefault(k, []):
                self.claims[k].append(me)
        self.plans[me] = seen_at(plan_folder, self.rel_to)

    def forget(self, pids):
        for k in list(self.claims):
            self.claims[k] = [p for p in self.claims[k] if p not in pids]
            if not self.claims[k]:
                del self.claims[k]
        for p in pids:
            self.plans.pop(p, None)

    def save(self):
        from .fsutil import write_text_atomic
        d = {"claims": dict(sorted(self.claims.items())), "plans": dict(sorted(self.plans.items()))}
        raw = dict(self.raw, **{self.section: d}) if self.section else d
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(self.path, json.dumps(raw, indent=1, sort_keys=True) + "\n")


class SharedClaims(Claims):
    """Claims on a target with no state of its own (an Altium 365 workspace) kept in two files: the project's
    (publishers_file: shared with the project, a clone or another computer sees it) and this computer's
    (computer_publishers_file: plan folders of other projects that push to the same workspace, R-FX18-3). A plan in
    the computer's file whose folder is not at its recorded path (the project moved or renamed, a drive not mounted)
    is brought in as gone: its components are held, named with the advice to push it once from where it is now, and it
    is dropped only by --forget-missing-plans (R-FX20-2). The computer's file is never copied into the project's. Plan
    folders on another computer, in another project, are in neither: see known_publishers (a component adopted from
    one is told so)."""

    def __init__(self, path, rel_to, section=None, computer=None):
        super().__init__(path, rel_to, section)
        self.borrowed = set()
        self.computer = Claims(computer, Path(computer).parent, section) if computer else None
        if self.computer is None:
            return
        for pid, rec in self.computer.plans.items():
            there = found_at(rec, self.computer.rel_to, pid) is not None
            mine = self.plans.get(pid)
            if mine is None:
                self.plans[pid] = {"abs": rec.get("abs")}
                self.borrowed.add(pid)
            elif there and found_at(mine, self.rel_to, pid) is None:
                mine["abs"] = rec.get("abs")
            for k, v in self.computer.claims.items():
                if pid in v and pid not in self.claims.get(k, []):
                    self.claims.setdefault(k, []).append(pid)

    def label(self, pid):
        rec = self.plans.get(pid) or {}
        return rec.get("path") or rec.get("abs") or pid

    def claim(self, keys, me, plan_folder):
        super().claim(keys, me, plan_folder)
        self.borrowed.discard(me)

    def save(self):
        merged = (self.claims, self.plans)
        try:
            own = {k: [p for p in v if p not in self.borrowed] for k, v in self.claims.items()}
            self.claims = {k: v for k, v in own.items() if v}
            self.plans = {p: v for p, v in self.plans.items() if p not in self.borrowed}
            super().save()
        finally:
            self.claims, self.plans = merged
        if self.computer is None:
            return
        live = {}
        for pid, rec in self.plans.items():          # this computer's file: the plans by full path; one not found
            f = found_at(rec, self.rel_to, pid) or found_at(rec, self.computer.rel_to, pid)   # keeps its record
            if f is not None:                                                                   # until forgotten
                live[pid] = {"abs": Path(f).resolve().as_posix()}
            elif pid in self.computer.plans:
                live[pid] = self.computer.plans[pid]
        self.computer.claims = {k: [p for p in v if p in live] for k, v in self.claims.items()}
        self.computer.claims = {k: v for k, v in self.computer.claims.items() if v}
        self.computer.plans = {p: r for p, r in live.items() if any(p in v for v in self.computer.claims.values())}
        try:
            self.computer.save()
        except OSError:                              # (a read-only settings folder: the project's file still holds)
            pass


def computer_publishers_file():
    """This computer's record of which plan folders pushed what to each Altium 365 workspace (all projects): in the
    ecadlib settings folder (userconfig.config_dir)."""
    from .userconfig import config_dir
    return config_dir() / "ecadlib_publishers.json"


OWNER = ".ecadlib_owner.json"                 # in an output folder: which plan folder wrote each library there


class OutputTaken(ValueError):
    """Another plan folder's library is in the output folder: not overwritten (R-FX15-4)."""


def claim_output(out, key, plan_folder, take_over=False, what="the library", check=None, shared=False, flag="--take-over", last=None):
    """Before a publisher writes library `key` (kicad-export:<lib>, kicad-pcm:<package id>, ...) into output folder
    `out` from plan_folder: another plan folder that wrote it there (or, check: any of those keys) keeps it, as one plan's
    export replaces the whole library and the other plan's released parts would change or go without its sign-off
    (R-FX15-4). Raises OutputTaken naming it (and whether its folder is gone), unless take_over. Then records this plan
    as its writer (shared: as one of several, for a target that keeps each plan's rows apart). last: the plan folder the
    target's own report names, for a folder whose record of writers is gone (or was never there): that plan, while it is
    where it was, keeps it too. Without one, a folder written before this was recorded is taken by its next writer."""
    out = Path(out)
    c = Claims(out / OWNER, out)
    me = c.me(plan_folder)
    live, gone = {}, []
    for k in check or [key]:
        lv, gn = c.others(k, me, plan_folder)
        live.update(lv)
        gone += [g for g in gn if g not in gone]
    if last and not any(c.claims.get(k) for k in check or [key]) and plan_at(last) is not None \
            and Path(last).resolve() != Path(plan_folder).resolve():
        pid = plan_id(last, create=False) or project_key(out, last)
        live[pid] = Path(last)
        c.plans.setdefault(pid, seen_at(last, out))
    if (live or gone) and not take_over:
        named = [c.label(p) for p in sorted(live)] + [c.label(p) for p in gone]
        why = (f"{out}: {what} there was written from another plan folder ({', '.join(named)}): not overwritten, as "
               "this plan's parts would replace that plan's (its released parts would change or go without its "
               f"sign-off). Write this plan into another folder (or under another --name), or pass {flag} to make "
               "this plan folder its writer")
        if gone:
            why += (f" ({', '.join(c.label(p) for p in gone)} is not found from here, at its path from this folder "
                    f"or its full path: if that plan folder or this folder was moved, run that plan once from where it is now; {flag} only "
                    "if that plan folder no longer exists)")
        raise OutputTaken(why)
    before = json.dumps([c.claims, c.plans], sort_keys=True)
    for k in set(check or []) | {key}:        # (a claim of this folder under the id it had before: this plan's)
        c.claims[k] = sorted({me if c.is_me(p, me, plan_folder) else p for p in c.claims.get(k, [])})
    if take_over:
        for k in check or [key]:
            c.claims[k] = [p for p in c.claims.get(k, []) if p == me]
    c.claims[key] = sorted(set(c.claims.get(key, [])) | {me}) if shared else [me]
    c.claims = {k: v for k, v in c.claims.items() if v}
    c.plans[me] = seen_at(plan_folder, out)
    c.plans = {p: v for p, v in c.plans.items() if any(p in v2 for v2 in c.claims.values())}
    if json.dumps([c.claims, c.plans], sort_keys=True) != before:
        c.save()
    return me


def publishers_file(plan_folder):
    """Where plan folders that share a target with no state of its own (an Altium 365 workspace) record what each
    released there: ecadlib_publishers.json beside the ecadlib.toml found from the plan folder upward (the project the
    plan folders belong to), else in the plan folder's parent (plan folders side by side)."""
    from .rules import FILES
    f = Path(plan_folder).resolve()
    for d in [f, *f.parents]:
        if any((d / n).is_file() for n in FILES):
            return (d if d != f else f.parent) / "ecadlib_publishers.json"
    return f.parent / "ecadlib_publishers.json"


def head_of(lg, part):
    """The ledger head of `part` (case-folded match when the spelling differs), or None; None for a ledger that can't
    tell (LedgerError)."""
    try:
        h = lg.head(part)
        if h is None:
            other = next((p for p in lg.parts() if p.casefold() == str(part).casefold()), None)
            h = lg.head(other) if other else None
        return h
    except (LG.LedgerError, OSError, ValueError):
        return None


def record_bom_usage(folder, bom, items):
    """The librarian's BOM is a user of every part it lists, at the revision released now."""
    lg = LG.Ledger(folder)
    if not lg.exists():
        return None
    parts = {it["name"]: {"revision": (lg.head(it["name"]) or {}).get("revision")} for it in items}
    return LG.record_usage(folder, project_key(folder, bom), parts, tool="bom")


def pending(folder):
    """Held changes waiting for a decision: [proposal]."""
    return LG.Ledger(lib_folder(folder)).proposals()
