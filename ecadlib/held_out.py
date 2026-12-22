"""Which library files of a librarian run may go out: one answer for every step that is given a folder of files instead
of the run's plan (altium-pkg FOLDER, altium365 plan --models, altium-native write, the app's Altium files step), and
for every publisher of another plan whose parts use a run's files (change_gate.publish_guard).

A run keeps the files of its held parts in models/ beside the released ones (the review and the next run need them),
and nothing in the folder says which is which: only the run's plan.json does. So a run's file is judged by that plan:
it goes when a part that passes the release check now uses it, and stays, with the reason, when only held parts use it
or none does. The rules themselves are the release check's (release_check.publish_problems) and change control's
(change_gate.preview_unsettled); nothing is decided here."""
import json
from pathlib import Path

HALVES, STATE = ("symbol", "footprint"), "librarian_state.json"
UNUSED = "no part the librarian released uses it"


def plans_above(folder):
    """The plan.json files in a folder and in the two above it (a run's models/ and models/SchLib/), nearest first."""
    d = Path(folder).resolve()
    return [p / "plan.json" for p in (d, d.parent, d.parent.parent) if (p / "plan.json").is_file()]


def _plans_of(folder):
    """The plan.json files a folder of Altium files can come from: those it lies in (plans_above), then the one an
    earlier altium-pkg named as its source (altium_pkg.json in the folder)."""
    src = Path(folder).resolve()
    yield from plans_above(src)
    try:
        s = json.loads((src / "altium_pkg.json").read_text(encoding="utf-8")).get("source")
    except (OSError, ValueError, AttributeError):
        s = None
    for p in ([Path(s), src / s] if s else []):
        if p.suffix.lower() == ".json" and p.is_file():
            yield p.resolve()
        elif p.is_dir() and p.resolve() != src:
            yield from plans_above(p)


def library_of(folder):
    """The plan.json of the ecadlib library a folder of Altium files comes from, or None (a folder of your own)."""
    return next(_plans_of(folder), None)


def librarian_run(plans):
    """The first of some plan.json files that the librarian wrote, as a Run. None: there is none, only an `altium365
    plan` or another tool's file of that name in a folder above your libraries. One beside a librarian_state.json is
    the librarian's, so it is an error when it cannot be read: never passed over."""
    from .kicad_export import PlanError, load_plan
    for plan in map(Path, plans):
        if not plan.is_file():
            continue
        try:
            run = Run(plan, load_plan(plan))
        except (ValueError, RecursionError) as e:
            if plan.with_name(STATE).is_file():
                raise PlanError(f"{plan}: what this librarian run holds cannot be read ({e})") from e
            continue
        if run.librarian:
            return run
    return None


def _files(it, base="."):
    """A part's library files (.SchLib, .PcbLib). base: the folder their paths are relative to."""
    return [Path(base) / m["file"] for m in map(it.get, HALVES) if isinstance(m, dict) and m.get("file")]


def _same(a, b):
    return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()


def ecadlib_wrote(f):
    """ecadlib wrote this library file: its recipe or edit record is beside it (the librarian leaves one with each)."""
    from . import altium_native as AN
    f = Path(f)
    return any(f.with_name(f.name + e).is_file() for e in (AN.EXT, AN.STATE_EXT))


class Run:
    """A plan.json asked part by part and file by file. items: its parts, when the caller has settled them already
    (change_gate.settled_plan). librarian: the librarian wrote it, not `altium365 plan` (only its parts have that key)."""

    def __init__(self, plan, items=None, rules=None):
        from . import kicad_export as KE, rules as RU
        self.plan = Path(plan)
        self.base = self.plan.parent
        self.items = KE.load_plan(plan) if items is None else items
        self.rules = RU.resolve(rules, self.base)
        self.librarian = (self.base / STATE).is_file() or any("librarian" in it for it in self.items)
        self._why, self._users = {}, {}
        for it in self.items:
            for f in _files(it):
                self._users.setdefault(f.name.lower(), []).append(it)

    def why(self, it):
        """Why a part of the plan stays: its recorded hold, else what the release check says of its files as they are
        now. [] = it goes."""
        if id(it) not in self._why:
            from . import release_check as RC
            self._why[id(it)] = (list(it.get("hold_reasons") or ["release check"]) if it.get("status") == "held"
                                 else RC.publish_problems(it, self.base, self.rules))
        return self._why[id(it)]

    def users(self, f):
        """The parts of the plan that use a .SchLib / .PcbLib of this name (by name: the folder can be a copy)."""
        return self._users.get(Path(f).name.lower(), [])

    def yours(self, f):
        """A library of your own in a folder below or beside the plan: no part of it uses the file, and the librarian did
        not write it (outside the run's models/, not marked as ecadlib's)."""
        f = Path(f).resolve()
        return not self.users(f) and (not self.librarian or not (
            f.is_relative_to(self.base.resolve() / "models") or ecadlib_wrote(f)))

    def stays(self, f, whole=False):
        """None when a released part uses the library file, or it is one of your own (yours; not with whole: the folder
        was named as the run's); else why it stays, in one line."""
        users = self.users(f)
        if any(not self.why(it) for it in users) or not whole and self.yours(f):
            return None
        from . import messages as M
        return "; ".join(f"{it['name']} is held: {M.explain(self.why(it)[0])['text']}" for it in users) or UNUSED

    def bars(self, it, files):
        """Why a part of another plan may not go out on library files, or None: this run released the same part (its MPN,
        else its name) on them. files: {library file: the run it is from}. A file of this run is known by its name
        (Altium may have written a package's libraries again), one of another run must be the same file byte for byte."""
        from . import messages as M
        from .change_gate import mpn_of
        key = lambda p: mpn_of(p.get("parameters")) or str(p.get("name")).casefold()

        def on_these(m):
            its = {g.name.lower(): g for g in _files(m, self.base)}
            return all(f.name.lower() in its and (r is self or _same(f, its[f.name.lower()])) for f, r in files.items())
        run, mine = "/".join(self.base.resolve().parts[-2:]), [m for m in self.items if key(m) == key(it)]
        if any(not self.why(m) and on_these(m) for m in mine):
            return None
        held = next((self.why(m)[0] for m in mine if self.why(m)), None)
        if held:
            return f"the librarian run {run} holds this part: {M.explain(held)['text']}"
        return (f"the librarian run {run} released this part on other library files" if mine else
                f"the librarian run {run} has not checked this part")


def _run_of(f, runs, own=None):
    """The librarian run a library file comes from: the one it lies in, or the one a package names; None when no run is
    known, or it is `own`. runs: {folder: Run or None}, kept between calls."""
    for d in (f.parent, f.parent.parent):                 # <models>/SchLib, <models>
        if d not in runs:
            run = librarian_run(_plans_of(d))             # judged by its own rules
            if run and run.base.resolve() == own:
                run = None
            elif run and run.plan not in runs:            # an edit of a released part nobody approved is held there too
                from .change_gate import preview_unsettled
                preview_unsettled(run.base, run.items, run.rules)
                runs[run.plan] = run
            runs[d] = run and runs[run.plan]
        if runs[d]:
            return runs[d]
    return None


def _hold(it, note):
    it["verify"] = [v for v in it.get("verify") or [] if v != note] + [note]
    it["status"], it["hold_reasons"] = "held", [f"verify: {note}"]


def hold_unreleased(items, base=".", own=None):
    """Hold each `ready` part of a plan that uses library files of a librarian run which did not release that part on
    them. `altium365 plan --models` on a run's models/ says `ready` as soon as the files are there, and a run's folder
    has the held parts' files too. The part gets a `verify` note, so every publisher and the next release check hold it
    until a person releases it (release-check --allow). -> {part: note}. base: the folder the items' paths are relative
    to. own: the folder of the plan being published, whose own files are not another run's."""
    from . import release_check as RC
    runs, out = {}, {}
    own = Path(own).resolve() if own else None
    for it in items:
        if not isinstance(it, dict) or it.get("status", "ready") not in RC.PUBLISHABLE:
            continue
        theirs = {f: r for f in (f.resolve() for f in _files(it, base)) for r in [_run_of(f, runs, own)]
                  if r and not r.yours(f)}
        notes = [r.bars(it, theirs) for r in dict.fromkeys(theirs.values())]
        if not notes or None in notes:
            continue
        note = next((n for n in notes if " holds this part: " in n), notes[0])
        if f"verify: {note}" not in RC.allow_of(it, base).get("failures", []):           # released anyway, on record
            _hold(it, note)
            out[it["name"]] = note
    return out


def hold_unknown(items, base="."):
    """`altium365 plan` without --unchecked: hold each `ready` part on library files ecadlib wrote that no librarian run
    is known for (a copy of a run's models/, a DbLib folder): what that run held is not known. altium-pkg refuses such a
    folder."""
    runs = {}
    for it in items:
        lost = [f.name for f in (f.resolve() for f in _files(it, base)) if ecadlib_wrote(f) and not _run_of(f, runs)]
        if it.get("status") == "ready" and lost:
            _hold(it, f"ecadlib wrote {' and '.join(lost)}, but nothing says which librarian run the file is from, so "
                      "whether that run released the part cannot be checked")
