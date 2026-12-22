"""A librarian run's files leave it by one way: the run's own plan.json.

A run keeps the files of its held parts in models/ beside the released ones (the review and the next run need them),
and nothing in the folder says which is which: only plan.json does. So the release check, which every publisher runs
again (release_check.publish_problems), fails a part of any other plan on a run's files (not_from_here), and a command
that is given the folder (altium-pkg, `altium365 plan --models`, altium-native write) takes the run's plan or names it
(plan_of). Library files ecadlib wrote that no run is known for (a copy of models/, a DbLib folder, an older ecadlib's
altium_models/) are held the same way: what the librarian said of them is not known. Your own libraries are yours."""
import functools, json, os
from pathlib import Path

UNUSED = "no part the librarian released uses it"


def librarian_plan(p):
    """The librarian wrote this plan file: its record is beside it, or its parts have a "librarian" entry (in every
    version; an `altium365 plan` or another tool's plan.json has neither). Asked of the bytes: a damaged one is still its."""
    p = Path(p)
    try:
        return p.name == "plan.json" and p.with_name("librarian_state.json").is_file() or b'"librarian":' in p.read_bytes()
    except OSError:
        return False


def run_at(p):
    """The librarian run a path names: the run's folder, its plan.json, its models/ or anything in there."""
    p = Path(p).resolve()
    return next((d for d in (p, *p.parents) if (p in (d, d / "plan.json") or p.is_relative_to(d / "models"))
                 and librarian_plan(d / "plan.json")), None)


def _packed_from(folder):
    """The run whose plan (or folder) altium-pkg names as the source of the package in this folder."""
    try:
        s = json.loads((Path(folder) / "altium_pkg.json").read_text(encoding="utf-8"))["source"]
        return run_at(s) or run_at(Path(folder) / s)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


def plan_of(folder):
    """The plan.json to use instead of a folder: that of the librarian run whose folder or models/ it is, or whose
    package (altium-pkg). None: no run's folder."""
    run = run_at(folder) or _packed_from(folder)
    return run and run / "plan.json"


def ecadlib_wrote(f):
    """ecadlib wrote this library file: its recipe or edit record is beside it (the librarian leaves one with each), or,
    for a bare copy, the file itself says so."""
    from . import altium_native as AN
    f = Path(f)
    return any(f.with_name(f.name + e).is_file() for e in (AN.EXT, AN.STATE_EXT)) or f.is_file() and _by_ecadlib(f, os.stat(f))


@functools.lru_cache(4096)                     # (asked once per part, also of a library that holds thousands)
def _by_ecadlib(f, stat):
    from .cfb import wrote
    return wrote(f.read_bytes())


def run_of(f):
    """The librarian run a library file is from, when that is known: it lies in its models/ or in a package of it."""
    f = Path(f).resolve()
    return run_at(f) or (ecadlib_wrote(f) and (_packed_from(f.parent) or _packed_from(f.parent.parent)) or None)


def not_from_here(item, files, base="."):
    """Why the plan in folder `base` may not publish this part on its library files, or None: the librarian wrote the part
    (such a part has a "librarian" entry, in every version) and the files are not another run's, or they are your own."""
    ours, lost = "librarian" in item, []
    for f in (Path(f).resolve() for f in files if f):
        run = run_of(f)
        if run and not (ours and run == Path(base).resolve()):
            return f"{f.name} is a file of the librarian run {run}, whose parts leave only through its own plan.json"
        if not run and not ours and ecadlib_wrote(f):
            lost.append(f.name)
    return f"ecadlib wrote {' and '.join(lost)}, but no librarian run of this plan checked the part" if lost else None


class UseItsPlan(ValueError):
    """A librarian run's files were asked for by another way than the run's plan.json, or that file would be lost."""
    plain_error = True                         # cliutil.friendly: the message and the hint as they are

    def __init__(self, msg, hint):
        super().__init__(msg)
        self.hint = hint


def check_own_plan(plan, items, base):
    """UseItsPlan for another plan file kept in a librarian run's folder (a copy of plan.json, an `altium365 plan`) with
    parts on the run's files: what the run held or a person rejected since is only in the run's plan.json."""
    own = Path(base) / "plan.json"
    if Path(plan).is_file() and own.is_file() and not os.path.samefile(plan, own) and any(
            run_of(own.parent / m["file"]) == own.parent.resolve() for it in items
            for m in (it.get("symbol"), it.get("footprint")) if isinstance(m, dict) and m.get("file")):
        raise UseItsPlan(f"{plan}: its parts use the files of the librarian run in this folder, which leave only through "
                         f"the run's own plan: use {own}", "that plan has what was held or rejected since")


def keep_plan(out):
    """UseItsPlan when a command would write its own output over a librarian's plan.json (or a copy of one)."""
    if librarian_plan(out):
        raise UseItsPlan(f"{out}: this is a librarian run's plan, with what was held and who released it: not written over",
                         "give another file or folder to -o")


def used(plan, rules=None):
    """{library file name, lower case: None when a released part of the plan uses it, else (status, why it stays)}. By
    name: the files can be a copy, or built again by Altium. A footprint the rules renamed goes by KiCad's name too."""
    from . import kicad_export as KE, messages as M, release_check as RC, rules as RU
    base, out = Path(plan).parent, {}
    rules = RU.resolve(rules, base)
    for it in KE.load_plan(plan):
        st = it.get("status")
        why = it.get("hold_reasons") or ["release check"] if st == "held" else RC.publish_problems(it, base, rules)
        for m, ext in ((it.get("symbol") or {}, ".schlib"), (it.get("footprint") or {}, ".pcblib")):
            for k in {Path(m.get("file") or "").name.lower(), str(m.get("kicad") or "").split(":")[-1].lower() + ext} - {"", ext}:
                if not why:
                    out[k] = None
                elif out.get(k, True):         # (several held parts: the first is named)
                    out.setdefault(k, ("awaiting_approval" if st == "awaiting_approval" else "held",
                                       f"{it['name']} is held: {M.explain(why[0])['text']}"))
    return out


def status_of(skipped):
    """"held" or "awaiting_approval" for one entry of kicad-export's "skipped" list ({"part", "why"})."""
    return "awaiting_approval" if str(skipped.get("why")).startswith("awaiting_approval") else "held"


def next_steps(plan, left):
    """What a person does for the parts that stay -> [(command, what for)]. left: their statuses."""
    from .cliutil import shell_word
    left, plan = set(left), shell_word(plan)
    return ([(f"ecadlib review {plan}", "the held parts")] if "held" in left else []) + \
        ([(f"ecadlib approve {plan} status", "the parts waiting for sign-off")] if "awaiting_approval" in left else [])
