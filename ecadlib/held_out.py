"""Which library files of a librarian run may go out: one answer for every step that is given a folder of files instead
of the plan (altium-pkg FOLDER, altium365 plan --models, altium-native write, the app's Altium files step).

A run keeps the files of its held parts in models/ beside the released ones (the review and the next run need them),
and nothing in the folder says which is which: only the run's plan.json does. So a run's file is judged by that plan:
it goes when a part that passes the release check now uses it, and stays, with the reason, when only held parts use it
or none does. The rules themselves are the release check's (release_check.publish_problems); nothing is decided here."""
import json
from pathlib import Path

HALVES = ("symbol", "footprint")
UNUSED = "no part the librarian released uses it"


def run_plan(folder):
    """The plan.json of the run a folder lies in: in the folder itself or in one of the two above it (a run's models/
    and models/SchLib/). None: no plan, a folder of your own."""
    d = Path(folder).resolve()
    return next((p / "plan.json" for p in (d, d.parent, d.parent.parent) if (p / "plan.json").is_file()), None)


class Run:
    """A plan.json asked part by part and file by file. items: its parts, when the caller has settled them already
    (change_gate.settled_plan)."""

    def __init__(self, plan, items=None, rules=None):
        from . import rules as RU
        self.plan = Path(plan)
        self.base = self.plan.parent
        self.items = json.loads(self.plan.read_text(encoding="utf-8")) if items is None else items
        self.rules = RU.resolve(rules, self.base)
        self._why, self._users = {}, {}
        for it in self.items:
            for f in ((it.get(h) or {}).get("file") for h in HALVES):
                if f:
                    self._users.setdefault(Path(f).name.lower(), []).append(it)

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

    def stays(self, f):
        """None when a released part uses the library file; else why it stays, in one line."""
        users = self.users(f)
        if any(not self.why(it) for it in users):
            return None
        from . import messages as M
        return "; ".join(f"{it['name']} is held: {M.explain(self.why(it)[0])['text']}" for it in users) or UNUSED
