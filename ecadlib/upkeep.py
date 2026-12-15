"""Weekly upkeep: run the lifecycle, upstream, Altium 365 drift and change-control checks in one go, report only what is
NEW since the last run, in one report (Markdown and JSON).

    python -m ecadlib upkeep PLAN|BOM [--checks lifecycle,upstream,a365,changes] [--state DIR] [-o REPORT]
        [--manifest models/manifest.json] [--bom BOM] [--workspace URL] [--apply]

Checks (each runs in-process; a check whose credentials are missing is skipped with a line saying so, never failed):
  lifecycle  lifecycle.py against Nexar / DigiKey / Mouser (needs at least one of NEXAR_CLIENT_ID+NEXAR_CLIENT_SECRET or
             NEXAR_SUPPLY_TOKEN, DIGIKEY_CLIENT_ID+DIGIKEY_CLIENT_SECRET, MOUSER_API_KEY). New: a part became NRND, last
             time buy or EOL/obsolete, stock fell to zero, a part recovered, or a newly listed part is already risky.
  upstream   upstream.check_kicad on the KiCad provenance manifest (kicad_import writes <out>/manifest.json; found next to
             the plan, in <plan dir>/models/, or given with --manifest). GITLAB_TOKEN optional. New: a KiCad source
             changed, was renamed or deleted since the last report. --apply reconverts parts whose sources *changed*
             (not renamed/deleted: those need a person); the report lists the library files it changed.
  a365       upstream.check_a365 against an Altium 365 workspace (NEXAR_TOKEN and --workspace, or [altium365] workspace
             in the rules). New: a drift row (missing, parameter, folder, symbol/footprint, revision) not reported before.
  changes    change control (#105), on a plan's library folder: changes to released parts held for approval, released
             parts edited on disk that no ecadlib writer has settled yet (files, fields, build recipes, 3D models), projects in
             the usage index (`ecadlib project scan`) that use an older revision than the released one, and KiCad
             projects there whose parts differ from the library in a way the [change] policy holds
             (`ecadlib project check`). Reports only; it never applies a change.
  store      the shared store, run by itself whenever [store] url is set or the plan holds a part that owes the store
             (never listed, never run otherwise), on a plan: parts built from a store record, or released by a store
             record's agreement, that the store has since withdrawn, disputes, no longer lists or no longer rates high
             enough, or that it cannot vouch for (switched off; its withdrawn list unreadable and no copy younger than
             30 days saved here), with the reason (the next librarian run holds them). Never an error.

State (--state DIR, default out/upkeep_state): one JSON file per check; what each run saw, so the next run reports only
transitions. Report: <REPORT>.md and <REPORT>.json (default out/upkeep). Exit codes: 0 nothing new, 1 new changes,
2 error (a check failed or bad input; the report is still written, state is not saved, so the next run reports the
same changes again).

Publishing was removed on 2026-12-15: upkeep no longer opens GitHub / GitLab issues or pull / merge requests
(--github, --gitlab and their --repo, --base, --gitlab-project, --gitlab-api are refused with a message saying so)
and no longer posts [notify] webhooks (--no-notify is still accepted and does nothing). The report is the output; a
CI job can put <REPORT>.md in its summary, as examples/upkeep.yml does.

Rules (ecadlib.toml, optional): [upkeep] checks = [...], schedule = "weekly"; [altium365] workspace = "https://...".
The price and stock check was cut on 2026-10-19: a "sourcing" in --checks or [upkeep] checks is skipped with a note."""
import argparse, hashlib, json, os, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
from . import userconfig as UC

CHECKS = ("lifecycle", "upstream", "a365", "changes")        # the default list ([upkeep] checks)
STORE_CHECKS = ("store",)                                     # run by itself when [store] url is set; may be named
CUT_CHECKS = ("sourcing",)                          # removed on 2026-10-19; an old list that names one still runs
DEFAULTS = {"schedule": "weekly", "checks": list(CHECKS)}
LIFECYCLE_ENV = "NEXAR_CLIENT_ID+NEXAR_CLIENT_SECRET (or NEXAR_SUPPLY_TOKEN), DIGIKEY_CLIENT_ID+DIGIKEY_CLIENT_SECRET, MOUSER_API_KEY"


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _fp(*parts):
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:20]


# ------------------------------------------------------------------ rules (ecadlib.rules when present)
def load_rules(path=None, start="."):
    try:
        from . import rules as RU
    except ImportError:
        RU = None
    if RU is not None:
        return RU.load(path, start=start)
    if not path:
        return {}
    p = Path(path)
    if p.suffix == ".toml":
        import tomllib
        return tomllib.loads(p.read_text(encoding="utf-8"))
    return json.loads(p.read_text(encoding="utf-8"))


def upkeep_rules(rules):
    u = dict(DEFAULTS)
    u.update((rules or {}).get("upkeep") or {})
    return u


# ------------------------------------------------------------------ inputs
class Source:
    """The input: a plan.json (every check) or a BOM (lifecycle); plus where the manifest is."""
    def __init__(self, path, manifest=None, bom=None, columns=None):
        self.path, self.columns = Path(path), columns   # columns: the rules' [bom] columns
        if not self.path.is_file():
            raise FileNotFoundError(f"input not found: {path}")
        self.kind = "plan" if self.path.suffix.lower() == ".json" else "bom"
        self.items = json.loads(self.path.read_text(encoding="utf-8")) if self.kind == "plan" else None
        if self.items is not None and not isinstance(self.items, list):
            raise ValueError(f"{path}: not an altium365 plan (expected a JSON list of items)")
        self.bom = Path(bom) if bom else (self.path if self.kind == "bom" else None)
        self.manifest = Path(manifest) if manifest else self._find_manifest()

    def _find_manifest(self):
        d = self.path.parent
        for c in (d / "manifest.json", d / "models" / "manifest.json", d / "altium_models_kicad" / "manifest.json"):
            if c.is_file():
                return c
        return None


class Ctx:
    """Clients the checks use; tests pass fakes. http: CachedHTTP-like; gitlab: upstream.GitLab; design: Nexar Design
    client with gql(); env: environment mapping (credential checks); store: a store_client.Store (None: [store])."""
    def __init__(self, http=None, gitlab=None, design=None, env=None, cache="out/http_cache", offline=False, store=None):
        self._http, self._gitlab, self.design, self.env = http, gitlab, design, os.environ if env is None else env
        self.store = store
        self.cache, self.offline = cache, offline

    @property
    def http(self):
        if self._http is None:
            from .httpcache import CachedHTTP
            self._http = CachedHTTP(self.cache, min_interval=1.0, ttl_s=12 * 3600, offline=self.offline)
        return self._http

    @property
    def gitlab(self):
        if self._gitlab is None:
            from .upstream import GitLab
            self._gitlab = GitLab(token=UC.secret("GITLAB_TOKEN", self.env))
        return self._gitlab


def _section(name, status="ok", reason=""):
    return {"check": name, "status": status, "reason": reason, "changes": [], "resolved": [], "notes": [],
            "applied": [], "_state": None}


def _change(kind, item, was="", now="", detail=""):
    return {"kind": kind, "item": item, "was": was, "now": now, "detail": detail}


def _load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


# ------------------------------------------------------------------ lifecycle
def check_lifecycle(src, state_dir, ctx, cfg, now, rules=None):
    from . import lifecycle as L
    sec = _section("lifecycle")
    from . import providers as P                     # [providers] unofficial = false keeps the JLCPCB search out
    provs = [c(ctx.http) for c in P.fence(L.PROVIDERS, rules)]
    with _environ(ctx.env):
        creds = [p.name for p in provs if p.name != "jlcpcb_search" and p.configured()]
        if not creds:
            sec.update(status="skipped", reason=f"no lifecycle credentials: set one of {LIFECYCLE_ENV}")
            return sec
        parts, skipped = L.merge(L.read_inputs([src.path] + ([src.bom] if src.bom and src.bom != src.path else []), src.columns))
        if not parts:
            sec.update(status="error", reason="no parts with an MPN or LCSC number in the input")
            return sec
        current, unconf = L.check_parts(parts, provs)
    state = L.load_state(state_dir / "lifecycle_state.json")
    rows = L.diff(state, current)
    if not any(r["answered"] for r in rows):
        sec.update(status="error", reason="no source answered for any part (quota, network or bad credentials)")
        return sec
    sev = lambda s: L.SEVERITY.get(s, -1)
    desc = lambda s, k: f"{L.LABEL.get(s, s or '-')}, stock {'-' if k is None else k}"
    for r in rows:
        item, was, cur = r["mpn"] or r["lcsc"], desc(r["prev_status"], r["prev_stock"]), desc(r["status"], r["stock"])
        if r["change"] == "worse":
            kind = ({"nrnd": "NRND", "ltb": "last time buy", "obsolete": "EOL"}[r["status"]]
                    if r["status"] != "unknown" and sev(r["status"]) > max(sev(r["prev_status"]), 0) else "stock-out")
            sec["changes"].append(_change(kind, item, was, cur, r["raw"]))
        elif r["change"] == "better":
            sec["changes"].append(_change("recovered", item, was, cur, r["raw"]))
        elif r["change"] == "new" and L.risky(r):
            sec["changes"].append(_change("new risky part", item, "(not watched)", cur, r["raw"]))
    if unconf:
        sec["notes"].append(f"not configured: {', '.join(unconf)}")
    if skipped:
        sec["notes"].append(f"skipped without MPN or LCSC: {', '.join(skipped)}")
    sec["notes"].append(f"{len(rows)} parts checked" + ("" if state.get("updated") else " (first run: baseline recorded)"))
    sec["_state"] = {"lifecycle_state.json": L.next_state(state, current, now)}
    return sec


class _environ:
    """Run provider code against ctx.env (tests pass a dict) without leaking it into os.environ afterwards."""
    def __init__(self, env):
        self.env = env

    def __enter__(self):
        if self.env is os.environ:
            return
        self.old = dict(os.environ)
        os.environ.clear()
        os.environ.update({k: v for k, v in self.env.items() if v is not None})

    def __exit__(self, *exc):
        if self.env is not os.environ:
            os.environ.clear()
            os.environ.update(self.old)


# ------------------------------------------------------------------ KiCad upstream
def _gate_folder(manifest):
    """The library folder change control keeps the ledger in for a manifest: the plan's folder, else the manifest's."""
    m = Path(manifest).parent
    return next((d for d in (m, m.parent) if (d / "plan.json").is_file()), m)


def check_upstream(src, state_dir, ctx, cfg, now, apply=False):
    from . import upstream as U
    sec = _section("upstream")
    if not src.manifest or not src.manifest.is_file():
        sec.update(status="skipped", reason="no KiCad provenance manifest (kicad_import writes OUT/manifest.json; "
                                            "pass --manifest)")
        return sec
    man = json.loads(src.manifest.read_text(encoding="utf-8"))
    rows, worst = U.check_kicad(man, ctx.gitlab)
    errs = [r for r in rows if r["status"] == "error"]
    for r in errs:
        sec["notes"].append(f"{r['entry']} {r['source']}: {r['summary']}")
    if errs and len(errs) == len(rows):
        sec.update(status="error", reason="every KiCad source failed: " + errs[0]["summary"])
        return sec
    old = _load(state_dir / "upstream_state.json", {"version": 1, "updated": None, "seen": {}})
    seen, applied = {}, {}
    if apply:
        ch = [r for r in rows if r["status"] == "changed"]
        if ch:
            pins = {r["_src"]["url"]: r["_text"] for r in ch if r["_src"].get("url") and r["_text"] is not None}
            todo = sorted({r["entry"] for r in ch})
            from . import change_gate as CG            # never applies a change to a released part: it is held (#105)
            done, held, gate_rows = CG.guarded_rewrite(
                src.manifest, "upstream-update",
                lambda: U.reconvert([man["entries"][e] for e in todo], src.manifest.parent, U.Pinned(ctx.http, pins)))
            for r in rows:
                rep = done.get(json.dumps(r["spec"], sort_keys=True))
                if rep:
                    r["update"] = "reconverted" if rep.get("ok") else f"reconvert failed: {rep.get('error')}"
                    out = str((src.manifest.parent / man["entries"][r["entry"]]["output"]).resolve())
                    if rep.get("ok") and out in held:
                        r["update"] = held[out]
                    elif rep.get("ok"):
                        applied[r["entry"]] = man["entries"][r["entry"]]["output"]
            if gate_rows:                              # the ledger and its blobs travel with the library files
                sec["ledger"] = [str(_gate_folder(src.manifest) / n) for n in ("library.ledger.jsonl", ".ecadlib")]
    for r in rows:
        if r["status"] in ("unchanged", "error"):
            continue
        key = _fp(r["entry"], r["source"], r["status"], hashlib.sha256((r["_text"] or r["summary"]).encode()).hexdigest())
        if r.get("update") == "reconverted":
            sec["changes"].append(_change("reconverted", r["entry"], r["source"], r["upstream_commit"] or "upstream", r["summary"]))
            continue                                       # the manifest now matches upstream: nothing left to remember
        if (r.get("update") or "").startswith("held:"):    # reported once when first held, then waits on a person
            hk = _fp(r["entry"], r["source"], "held", key)
            seen[hk] = {"entry": r["entry"], "source": r["source"], "status": "held",
                        "first_seen": old["seen"].get(hk, {}).get("first_seen", now)}
            if hk not in old["seen"]:
                sec["changes"].append(_change("held for approval", r["entry"], r["source"],
                                              r["upstream_commit"] or "upstream", r["update"][len("held: "):]))
        seen[key] = {"entry": r["entry"], "source": r["source"], "status": r["status"], "first_seen": old["seen"].get(key, {}).get("first_seen", now)}
        if key not in old["seen"]:
            sec["changes"].append(_change(f"KiCad {r['status']}", r["entry"], r["source"],
                                          (r["upstream_commit"] + " " + r["upstream_date"]).strip() or r["status"],
                                          r["summary"] + (f" [{r['update']}]" if r.get("update") else "")))
    failed = {(r["entry"], r["source"]) for r in errs}
    for k, v in old["seen"].items():
        if k not in seen and (v["entry"], v["source"]) in failed:
            seen[k] = v                                    # could not check it this time: still outstanding
    for k, v in old["seen"].items():
        if k not in seen and not any(c["item"] == v["entry"] and c["kind"] == "reconverted" for c in sec["changes"]):
            sec["resolved"].append(_change("resolved", v["entry"], v["source"], "no longer reported", v["status"]))
    sec["applied"] = [str(src.manifest.parent / f) for f in sorted(set(applied.values()))]
    if sec["applied"]:
        sec["applied"].append(str(src.manifest))
    sec["applied"] += sec.pop("ledger", [])
    counts = {s: sum(v == s for v in worst.values()) for s in U.RANK}
    sec["notes"].append(f"manifest `{src.manifest}`: " + ", ".join(f"{v} {s}" for s, v in counts.items() if v))
    unsafe = [r["entry"] for r in rows if r["status"] in ("renamed", "deleted")]
    if apply and unsafe:
        sec["notes"].append(f"not applied (renamed/deleted upstream, needs a person): {', '.join(sorted(set(unsafe)))}")
    if errs:
        sec["status"], sec["reason"] = "error", f"{len(errs)} KiCad source(s) could not be checked"
    sec["_state"] = {"upstream_state.json": {"version": 1, "updated": now, "seen": seen}}
    return sec


# ------------------------------------------------------------------ Altium 365 drift
def check_a365(src, state_dir, ctx, cfg, now, workspace=None, rules=None):
    from . import upstream as U
    sec = _section("a365")
    if src.kind != "plan":
        sec.update(status="skipped", reason="needs a plan.json (drift compares the plan with the workspace)")
        return sec
    if not workspace:
        sec.update(status="skipped", reason="no workspace: pass --workspace URL or set [altium365] workspace in ecadlib.toml")
        return sec
    client = ctx.design
    if client is None:
        token = UC.secret("NEXAR_TOKEN", ctx.env)
        if not token:
            sec.update(status="skipped", reason="NEXAR_TOKEN not set (Nexar user token: design.domain, user.access, openid)")
            return sec
        from .altium365 import Nexar
        client = Nexar(token)
    old = _load(state_dir / "a365_state.json", {"version": 1, "updated": None, "revisions": None, "seen": []})
    rows, revs = U.check_a365(src.items, U.workspace_components(client, workspace), None, old.get("revisions"), rules)
    seen = []
    for r in rows:
        key = _fp(r["name"], r["status"], r["field"], r["plan"], r["workspace"])
        seen.append(key)
        if key not in old["seen"]:
            sec["changes"].append(_change(f"A365 {r['status']}", r["name"], r["plan"], r["workspace"],
                                          " ".join(x for x in (r["field"], r["detail"]) if x)))
    sec["resolved"] = [_change("resolved", "", "", "", f"{n} drift row(s) from earlier runs no longer seen")] \
        if (n := len(set(old["seen"]) - set(seen))) else []
    sec["notes"].append(f"{len(rows)} drift rows in `{workspace}`, {len(sec['changes'])} new")
    sec["_state"] = {"a365_state.json": {"version": 1, "updated": now, "revisions": revs, "seen": seen}}
    return sec


# ------------------------------------------------------------------ change control: held changes and project drift
def check_changes(src, state_dir, ctx, cfg, now, rules=None):
    from . import change_diff as CD, change_gate as CG, ledger as LG
    sec = _section("changes")
    if src.kind != "plan":
        sec.update(status="skipped", reason="needs a plan.json (change control keeps its ledger next to the plan)")
        return sec
    folder = CG.lib_folder(src.path.parent)
    lg = LG.Ledger(folder)
    if not lg.exists():
        sec.update(status="skipped", reason="no part ledger yet (it starts when a part passes the release check)")
        return sec
    old = _load(state_dir / "changes_state.json", {"version": 1, "updated": None, "seen": []})
    seen = []

    def report(key, kind, item, was, now_, detail):
        seen.append(key)
        if key not in old["seen"]:
            sec["changes"].append(_change(kind, item, was, now_, detail))

    held = CG.pending(folder)
    for p in held:
        report(_fp("held", p["part"], p.get("digest")), "held for approval", p["part"], f"r{p.get('base')}",
               "proposed by " + str(p.get("writer") or "?"), CD.summary(p.get("changes") or []) +
               f" (ecadlib part show {src.path} {p['part']})")
    # released parts edited on disk that no writer has settled yet (read only: nothing is held or put back here)
    items = [i for i in CG.read_plan(folder) if isinstance(i, dict) and i.get("name")]
    unsettled = CG.preview_unsettled(folder, json.loads(json.dumps(items)), rules=rules)
    for part, summary in sorted(unsettled.items()):
        report(_fp("unsettled", part, summary), "edited, not settled", part, f"r{lg.head(part)['revision']}",
               "held at the next ecadlib write", summary)
    edited_sides = set()
    for it in items:
        head = lg.head(it["name"])
        if not head:
            continue
        sides = {}
        for r in (head.get("files") or {}).values():
            f = Path(r["path"]) if Path(r["path"]).is_absolute() else folder / r["path"]
            if f.is_file() and LG.sha_bytes(f.read_bytes()) == r.get("sha256"):
                sides.update(LG.side_drift(r, f))
        if sides:
            edited_sides.add(it["name"])
            names = ", ".join(sorted({Path(p).name for p in sides}))
            report(_fp("unsettled-side", it["name"], *sorted(sides)), "edited, not settled", it["name"],
                   f"r{head['revision']}", "the released file is put back at the next ecadlib write",
                   f"{names} differ from the released revision (Altium's own rebuild makes the library from them)")
    behind = 0
    for proj, row in sorted(LG.load_usage(folder)["projects"].items()):
        for part, rec in sorted((row.get("parts") or {}).items()):
            head, rev = lg.head(part), rec.get("revision")
            if head and rev and rev < head["revision"]:
                behind += 1
                a, b = lg.revision(part, rev), head
                ch = CD.diff(lg.fingerprint(a), lg.fingerprint(b)) if a else []
                report(_fp("behind", proj, part, rev, head["revision"]), "project uses an older revision",
                       f"{proj}: {part}", f"r{rev}", f"r{head['revision']}", CD.summary(ch) or "")
        p = (folder / proj).resolve()
        if row.get("tool") == "kicad" and p.exists():
            try:
                from . import project_check as PJ
                res = PJ.check_kicad(p, use_global=True)
            except Exception as e:             # one project never stops the rest
                sec["notes"].append(f"{proj}: project check failed ({type(e).__name__}: {e})")
                continue
            for r in res["rows"]:
                if r["action"] == "hold":
                    report(_fp("drift", proj, r["id"], json.dumps(r["changes"], sort_keys=True)), "library changed under project",
                           f"{proj}: {r['id']}", ", ".join(r["refs"][:8]), r["worst"], r["summary"])
    sec["resolved"] = [_change("resolved", "", "", "", f"{n} item(s) from earlier runs no longer seen")] \
        if (n := len(set(old["seen"]) - set(seen))) else []
    edited = sorted(set(unsettled) | edited_sides)
    if edited:                                 # found on disk, not settled: every run says so until a writer settles it
        sec.update(status="attention", reason=f"{len(edited)} released part(s) edited, not settled: "
                                              f"{', '.join(edited[:8])}{' ...' if len(edited) > 8 else ''} (held or put "
                                              f"back at the next ecadlib write)")
    sec["notes"].append(f"{len(held)} change(s) held for approval; {behind} project part(s) on an older revision")
    sec["_state"] = {"changes_state.json": {"version": 1, "updated": now, "seen": seen}}
    return sec


# ------------------------------------------------------------------ shared store
def _store_on(rules, ctx):
    """A shared store is set: [store] url (accept not "off"), or the ready Store a caller (a test) put in ctx."""
    from . import store_client as SC
    st = getattr(ctx, "store", None)
    return bool(st.enabled) if st is not None else SC.configured(rules)


def _owes_store(src):
    """The plan holds a part that owes the shared store (store_client.depends): built from a record, or released by a
    record's agreement. Such a part is checked whether or not a store is set (a store that is off cannot vouch)."""
    from . import store_client as SC
    return getattr(src, "kind", "") == "plan" and any(isinstance(it, dict) and SC.depends(it)
                                                      for it in getattr(src, "items", None) or [])


def check_store(src, state_dir, ctx, cfg, now, rules=None, store=None):
    """Parts of the plan that owe the shared store (store_client.depends: built from a record, source
    store:<key_id>@r<rev>, or released by a record's agreement, store_check) where that no longer holds
    (store_client.problems: withdrawn, disputed, no longer listed, below [store] accept, or the store's withdrawn list
    cannot be read). store: a ready store_client.Store (tests); None = the one [store] names, with --offline and
    --cache."""
    from . import store_client as SC
    sec = _section("store")
    if store is None:
        store = SC.from_rules(rules or {}, cache_dir=ctx.cache, offline=ctx.offline)
    off = not store.enabled or store.accept == "off"
    if off and not _owes_store(src):
        sec.update(status="skipped", reason="no shared store set ([store] url is empty, or accept = \"off\")")
        return sec
    if src.kind != "plan":
        sec.update(status="skipped", reason="needs a plan.json (the parts' sources say which store record each came from)")
        return sec
    old = _load(state_dir / "store_state.json", {"version": 1, "updated": None, "seen": []})
    seen, n = [], 0
    for it in src.items or []:
        if not isinstance(it, dict) or not SC.depends(it):
            continue
        n += 1
        from . import release_check as RC       # only a release-anyway the ledger records (review 2026-11-23, 2.4)
        covered = set(RC.allow_of(it, src.path.parent).get("failures") or [])
        for d, why in SC.problems(it, None if off else store):
            if any(why in str(c) for c in covered):   # a person released it despite this already
                continue
            p = SC.note_for(d, why)
            key = _fp("store", it.get("name"), p)
            seen.append(key)
            if key not in old["seen"]:
                kind = "store: " + ("cannot vouch" if d.get("unchecked") else "lifted holds back" if d["kind"] == "lifted"
                                    else "withdrawn" if "withdrawn from" in why else "disputed" if "disputed" in why
                                    else "record no longer stands")
                sec["changes"].append(_change(kind, it.get("name"), f"store:{d['key_id']}@r{d['rev']}",
                                              "held at the next librarian run", p))
    sec["notes"] += [SC.safe(t) for t in store.trouble]
    sec["notes"].append(f"{n} part(s) owe the shared store (built from it, or released by its agreement)"
                        + ("; the store is switched off, so they are held until a person releases them or it is on "
                           "again" if off else ""))
    sec["resolved"] = [_change("resolved", "", "", "", f"{k} item(s) from earlier runs no longer seen")] \
        if (k := len(set(old["seen"]) - set(seen))) else []
    sec["_state"] = {"store_state.json": {"version": 1, "updated": now, "seen": seen}}
    return sec


# ------------------------------------------------------------------ run, report, state
TITLES = {"lifecycle": "Lifecycle (NRND / EOL / stock)", "upstream": "KiCad upstream",
          "a365": "Altium 365 drift", "changes": "Change control (held changes, project drift)",
          "store": "Shared store (withdrawn or disputed records)",
          "sourcing": "Price and stock (removed)"}


def run(input_path, checks=None, state_dir="out/upkeep_state", out="out/upkeep", manifest=None, bom=None,
        workspace=None, apply=False, rules=None, ctx=None, now=None, save=True):
    """Run the checks, write <out>.md and <out>.json, save the state (save=False leaves that to save_state)."""
    cfg = upkeep_rules(rules)
    asked = bool(checks)
    checks = list(checks or cfg["checks"])
    cut = [c for c in checks if c in CUT_CHECKS]
    checks = [c for c in checks if c not in CUT_CHECKS]
    bad = [c for c in checks if c not in CHECKS + STORE_CHECKS]
    if bad:
        raise ValueError(f"unknown check(s) {', '.join(bad)}; choose from {', '.join(CHECKS + STORE_CHECKS)}")
    workspace = workspace or ((rules or {}).get("altium365") or {}).get("workspace") or None
    ctx, now, state_dir = ctx or Ctx(), now or _now(), Path(state_dir)
    src = Source(input_path, manifest, bom, dict(((rules or {}).get("bom") or {}).get("columns") or {}) or None)
    if not asked and "store" not in checks and (_store_on(rules, ctx) or _owes_store(src)):
        checks.append("store")     # the shared store's check runs by itself whenever a store is set, or the plan holds
    prev = _load(state_dir / "upkeep_last.json", {}).get("date")   # a part that owes it; never otherwise
    sections = []
    for name in checks:
        try:
            if name == "lifecycle":
                sec = check_lifecycle(src, state_dir, ctx, cfg, now, rules)
            elif name == "upstream":
                sec = check_upstream(src, state_dir, ctx, cfg, now, apply)
            elif name == "changes":
                sec = check_changes(src, state_dir, ctx, cfg, now, rules)
            elif name == "store":
                sec = check_store(src, state_dir, ctx, cfg, now, rules, getattr(ctx, "store", None))
            else:
                sec = check_a365(src, state_dir, ctx, cfg, now, workspace, rules)
        except Exception as e:                       # one broken check never hides the others
            sec = _section(name, "error", f"{type(e).__name__}: {e}")
        sections.append(sec)
    for name in cut:
        sections.append(_section(name, "skipped", "the price and stock check was removed from ecadlib on 2026-10-19"))
    new = sum(len(s["changes"]) for s in sections)
    error = any(s["status"] == "error" for s in sections)
    rep = {"version": 1, "date": now, "previous_run": prev, "input": str(input_path), "input_kind": src.kind,
           "schedule": cfg["schedule"], "checks": sections, "new_changes": new,
           "applied_paths": [p for s in sections for p in s["applied"]], "exit_code": 2 if error else 1 if new else 0,
           "state_dir": str(state_dir), "report": str(Path(out).with_suffix(".md"))}
    write_report(rep, out)
    if save:
        save_state(rep, state_dir)
    return rep


def save_state(rep, state_dir):
    """Write each check's new state (only checks that ran cleanly, "attention" included: what they found was
    reported; an errored check keeps its old state)."""
    d = Path(state_dir)
    d.mkdir(parents=True, exist_ok=True)
    from .fsutil import write_text_atomic          # a run killed (or a full disk) mid-write leaves the old file whole
    for s in rep.get("checks") or []:
        if s.get("status") in ("ok", "attention") and s.get("_state"):
            for f, data in s["_state"].items():
                write_text_atomic(d / f, json.dumps(data, indent=1, sort_keys=True))
    write_text_atomic(d / "upkeep_last.json", json.dumps({"date": rep.get("date"), "new_changes": rep.get("new_changes", 0)},
                                                         indent=1))


def _esc(v):
    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ")


def markdown(rep, limit=None):
    day = rep["date"][:10]
    md = [f"# Library upkeep {day}", "",
          f"Input `{rep['input']}` ({rep['input_kind']}), run {rep['date']}; previous run: {rep['previous_run'] or 'none'}.", ""]
    md.append(f"**{rep['new_changes']} new change(s)** since the last run." if rep["new_changes"] else "Nothing new since the last run.")
    md += ["", "| Check | Result | New | Notes |", "|---|---|---|---|"]
    for s in rep["checks"]:
        res = s["status"] + (f": {s['reason']}" if s["reason"] else "")
        md.append(f"| {TITLES[s['check']]} | {_esc(res)} | {len(s['changes']) if s['status'] != 'skipped' else '-'} | "
                  f"{_esc('; '.join(s['notes'])[:300])} |")
    for s in rep["checks"]:
        if not (s["changes"] or s["resolved"]):
            continue
        md += ["", f"## {TITLES[s['check']]}", "", "| Change | Item | Was | Now | Detail |", "|---|---|---|---|---|"]
        rows = s["changes"] + s["resolved"]
        for c in rows[:limit] if limit else rows:
            md.append(f"| {_esc(c['kind'])} | {_esc(c['item'])} | {_esc(c['was'])} | {_esc(c['now'])} | {_esc(c['detail'])[:400]} |")
        if limit and len(rows) > limit:
            md.append(f"| ... | {len(rows) - limit} more in the JSON report | | | |")
    if rep["applied_paths"]:
        md += ["", "## Applied", "", "KiCad parts whose sources changed were reconverted; changed files:", ""]
        md += [f"- `{p}`" for p in rep["applied_paths"]]
    md += ["", f"<sub>ecadlib upkeep ({rep['schedule']}); state `{rep['state_dir']}`. Only changes not reported by an "
               "earlier run are listed.</sub>"]
    return "\n".join(md) + "\n"


def write_report(rep, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".md").write_text(markdown(rep), encoding="utf-8")
    clean = {**rep, "checks": [{k: v for k, v in s.items() if not k.startswith("_")} for s in rep["checks"]]}
    out.with_suffix(".json").write_text(json.dumps(clean, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ CLI
# Publishing to GitHub / GitLab and the [notify] webhooks were removed on 2026-12-15; these options are still read so
# an old job gets a message saying so instead of argparse's "unrecognized arguments".
REMOVED_FLAGS = ("--github", "--gitlab", "--repo", "--base", "--gitlab-project", "--gitlab-api")
REMOVED_LAST = "git+https://github.com/oliBrowne/PCBLIVINGLIBRARY@a1123a0d"   # the last code that had them


def main(argv=None, ctx=None):
    ap = argparse.ArgumentParser(description="Weekly library upkeep: lifecycle, KiCad upstream, Altium 365 drift "
                                             "and change control; one report of what is new")
    ap.add_argument("input", help="altium365 plan.json (all checks) or a BOM .csv/.xlsx (lifecycle)")
    ap.add_argument("--checks", help=f"comma list from {','.join(CHECKS + STORE_CHECKS)} (default: [upkeep] checks, else "
                                     "all; store runs by itself when [store] url is set)")
    ap.add_argument("--state", default="out/upkeep_state", help="folder with the last run's state")
    ap.add_argument("-o", "--out", default="out/upkeep", help="report path stem (.md and .json)")
    ap.add_argument("--manifest", help="KiCad provenance manifest.json (default: next to the plan, or <plan dir>/models/)")
    ap.add_argument("--bom", help="BOM whose lines the lifecycle check adds when the input is a plan")
    ap.add_argument("--workspace", help="Altium 365 workspace URL for the a365 check")
    ap.add_argument("--apply", action="store_true", help="reconvert KiCad parts whose sources changed (safe fixes only)")
    for flag in REMOVED_FLAGS:                       # removed 2026-12-15: refused with a message (below)
        ap.add_argument(flag, dest="removed_" + flag[2:].replace("-", "_"), help=argparse.SUPPRESS)
    ap.add_argument("--no-notify", action="store_true", help=argparse.SUPPRESS)   # nothing is posted any more
    ap.add_argument("--rules", help="ecadlib.toml (default: searched from the input's folder)")
    from .firstrun import default_cache    # <workspace>/http_cache when a workspace is set up
    ap.add_argument("--cache", default=default_cache())
    ap.add_argument("--offline", action="store_true", help="HTTP cache only")
    ap.add_argument("--no-save", action="store_true", help="do not update the state (dry run)")
    a = ap.parse_args(argv)
    gone = [f for f in REMOVED_FLAGS if getattr(a, "removed_" + f[2:].replace("-", "_")) is not None]
    if gone:
        print(f"upkeep: {', '.join(gone)}: publishing was removed on 2026-12-15 (upkeep no longer opens GitHub / GitLab "
              f"issues or pull / merge requests). Run it without {'that option' if len(gone) == 1 else 'those options'}: "
              f"the report ({Path(a.out).with_suffix('.md')} and .json) is the output. Nothing was checked or saved. "
              f"The last code with it: pip install \"{REMOVED_LAST}\"", file=sys.stderr)
        return 2
    try:
        rules = load_rules(a.rules, start=str(Path(a.input).resolve().parent))
        checks = [c.strip() for c in a.checks.split(",") if c.strip()] if a.checks else None
        rep = run(a.input, checks, a.state, a.out, a.manifest, a.bom, a.workspace, a.apply, rules,
                  ctx or Ctx(cache=a.cache, offline=a.offline), save=False)
    except Exception as e:
        from .cliutil import refuse
        return refuse("upkeep", e, "check the input, --state and --rules files (`ecadlib upkeep -h`)")
    for s in rep["checks"]:
        print(f"{s['check']:<10} {s['status']:<8} {len(s['changes'])} new" + (f"  {s['reason']}" if s["reason"] else ""))
        for c in s["changes"]:
            print(f"    {c['kind']:<16} {str(c['item'])[:32]:<32} {str(c['was'])[:28]} -> {str(c['now'])[:28]}")
    print(f"{rep['new_changes']} new change(s) -> {Path(a.out).with_suffix('.md')} and .json")
    if not a.no_save:
        save_state(rep, a.state)
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
