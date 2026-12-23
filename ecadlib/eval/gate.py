"""Accuracy gate for CI: the 331-case eval set, offline, against a committed baseline (`ecadlib eval gate`).

    ecadlib eval gate                    run and check against ecadlib/eval/baselines/kicad-v1.json (exit 1 on a drop)
    ecadlib eval gate --update           run and rewrite the baseline (commit it: a deliberate change is one reviewed diff)
    ecadlib eval gate --make-replay      rebuild the committed replay pack (ecadlib/eval/replay/kicad-v1.json.gz)

What runs: `eval run` with sources `standard,datasheet`, no network at all (every HTTP request is refused and counted)
and the datasheet step answered from the replay pack. The pack is SYNTHETIC, not a model's reading: for every case it
holds the answer a perfect reader would give, in the Messages API shape the reader validates (strict output schema):
  * packages in the standard table (ecadlib/package_specs/standard.json.gz: gullwing, no-lead, QFP, chip) as printed
    dimensions (min / nom / max in mm, labelled like a JEDEC drawing): the IPC-7351B generator builds the land;
  * every other package (BGA, connectors, THT, power, hand-drawn standard parts) as the land-pattern table (pad_table)
    copied from the case's reference pads, with the courtyard box as the body outline;
  * pins: the case's pin numbers and names.
So the gate measures the pipeline (reader checks, spec conversion, footprint generator, pad tables, symbol writer,
librarian, scorer), not a model. A real model's accuracy is `eval run --record` / `--replay` with a key.

Fails when (a) a family's pass rate drops more than --tol (default 0.01) below the baseline, (b) a case that passes
in the baseline now fails, or (c) a case the baseline lists as held is now released (`ready`): its hold may be lost, and
the pass rate cannot show that (code audit 2026-12-21: with every hold switched off the gate stayed green). If the
release is meant, `--update` writes it into the baseline, one line per part, so that it shows in the pull request. New
passes and parts that are now held are reported; `--update` locks them in."""
import argparse, copy, gzip, json, sys, tempfile, time
from pathlib import Path

from .. import rules as RU
from . import runner as R

HERE = Path(__file__).parent
BASELINES, REPLAYS = HERE / "baselines", HERE / "replay"
SOURCES = ["standard", "datasheet"]
MODEL = "claude-opus-5-5"            # the model named in the synthetic messages (the default; frontier tier, no extra rails)
LABELS = {"pitch": "e", "body_length": "D", "body_width": "E1", "lead_span": "E", "terminal_length": "L",
          "terminal_width": "b", "height_max": "A", "inner_span": "E3", "pitch_y": "e1", "ball_diameter": "b",
          "land_diameter": "b1", "drill": "d", "lead_span_y": "D1", "courtyard_excess": "CE"}
TYPED = ("gullwing", "qfn", "qfp", "chip")


def baseline_path(set_name="kicad-v1"):
    return BASELINES / f"{Path(set_name).stem}.json"


def replay_path(set_name="kicad-v1"):
    return REPLAYS / f"{Path(set_name).stem}.json.gz"


# ---------------------------------------------------------------- synthetic answers
def _complete(v, sch):
    """Fill every property strict structured outputs would return (null when the schema allows it), recursively."""
    alts = sch.get("anyOf")
    if alts:
        if v is None:
            return None
        for a in alts:
            if a.get("type") == "null":
                continue
            if (a.get("type") == "object") == isinstance(v, dict) and (a.get("type") == "array") == isinstance(v, list):
                return _complete(v, a)
        return v
    if sch.get("type") == "object" and isinstance(v, dict):
        return {k: _complete(v.get(k), s) for k, s in sch.get("properties", {}).items()}
    if sch.get("type") == "array" and isinstance(v, list) and "items" in sch:
        return [_complete(x, sch["items"]) for x in v]
    return v


def _dim(key, v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        mn = mx = None
        nom = v
        if key == "height_max":
            nom, mx = None, v
    elif "tol" in v:
        nom, mn, mx = v["nom"], round(v["nom"] - v["tol"], 4), round(v["nom"] + v["tol"], 4)
    else:
        mn, nom, mx = v.get("min"), v.get("nom"), v.get("max")
    return {"label": LABELS.get(key, key), "min": mn, "nom": nom, "max": mx, "unit": "mm", "page": 1, "figure": "package outline"}


def _typed(name, e):
    from .. import datasheet as D
    pkg = {"name": name, "description": f"{name} (synthetic answer from the standard table)", "package_type": e["package_type"],
           "unresolved": [], "drawing": "synthetic"}
    for k, v in e.items():
        if k in ("lib", "source", "name", "package_type"):
            continue
        if k in D.DIMS or k in D.NUM_DIMS:
            pkg[k] = _dim(k, v)
        elif k == "exposed_pad":
            pkg[k] = {d: _dim(f"exposed_pad.{d}", v[d]) for d in ("length", "width")}
        else:
            pkg[k] = copy.deepcopy(v)
    return pkg


def _pin_count(pt):
    """Distinct numbered pins of the table as footprint_adv lays it out (an exposed pad split in parts counts once;
    mounting / shield pads and holes do not), the number a drawing states."""
    from .. import footprint_adv as FA
    try:
        pads = FA.table_layout({"name": "x", "package_type": "custom", "pad_table": copy.deepcopy(pt)})[0]
    except Exception:                                # a table the layout rejects: no count (the reader's run reports why)
        return None
    return len({p["num"] for p in pads if p["role"] in FA.PIN_ROLES and p["num"].strip()}) or None


def _table(name, ref):
    """The reference pads as the land-pattern table a reader copies from a drawing (KiCad frame: mm, +Y down)."""
    pads, xs, ys = [], [], []
    for num, x, y, w, h, drill in ref["pads"]:
        p = {"number": num, "x": x, "y": y, "w": w, "h": h}
        if drill:
            p["type"], p["drill"] = ("tht" if num else "npth"), drill
        pads.append(p)
        xs += [x]; ys += [y]
    tht = any(p.get("type") == "tht" for p in pads)
    c = ref.get("courtyard") or []
    if len(c) != 4 and ref["pads"]:                  # a maker's land gives no courtyard (Maker:... references): the body
        c = [min(p[1] - p[3] / 2 for p in ref["pads"]) - 0.25, min(p[2] - p[4] / 2 for p in ref["pads"]) - 0.25,   # as
             max(p[1] + p[3] / 2 for p in ref["pads"]) + 0.25, max(p[2] + p[4] / 2 for p in ref["pads"]) + 0.25]  # read is the pads' box
    body = {"x1": c[0] + 0.25, "y1": c[1] + 0.25, "x2": c[2] - 0.25, "y2": c[3] - 0.25} if len(c) == 4 else None
    pt = {"unit": "mm", "y_axis": "down", "view": "top", "origin": "datum",
          "center_at": {"x": round((min(xs) + max(xs)) / 2, 4), "y": round((min(ys) + max(ys)) / 2, 4)},
          "footprint_origin": "pin1" if tht else "center", "pads": pads}
    if body:
        pt["body"] = {k: round(v, 4) for k, v in body.items()}
    return {"name": name, "description": f"{name} (synthetic answer from the reference land)", "package_type": "custom",
            "pin_count": _pin_count(pt), "pad_table": pt, "courtyard_excess": _dim("courtyard_excess", 0.25),
            "mount": "tht" if tht else None, "unresolved": [], "drawing": "synthetic"}


def synth_answer(case, ref, table=None):
    """One case -> the extraction (datasheet output schema) a perfect reader would return."""
    from .. import datasheet as D, stdparts
    table = stdparts.packages() if table is None else table
    name = case["footprint"].split(":", 1)[1]
    e = table.get(name)
    pkg = _typed(name, e) if e and e["package_type"] in TYPED else _table(name, ref)
    fam = case["family"]
    n = len(case["pins"])
    pins = [{"num": str(num), "name": nm, "type": "passive" if fam in ("chip", "diode") else "io",
             "side": "left" if i < (n + 1) // 2 else "right", "page": 1} for i, (num, nm) in enumerate(case["pins"])]
    ext = {"package": pkg, "pin_table": {"page": 1, "figure": "pin table", "rows": n}, "pins": pins,
           "symbol_description": f"{case['description']} (synthetic)", "notes": [], "embedded_instructions": []}
    return _complete(ext, D.output_schema())


def _check_dims(p, names):
    """The first answer's dimensions as the second read gives them: one named record each, the numbers as printed text."""
    out = []
    for name in names:
        v = p
        for key in name.split("."):
            v = v.get(key) if isinstance(v, dict) else None
        if isinstance(v, (int, float)):                    # (a bare number: the pitch)
            v = {"nom": v, "unit": "mm"}
        if isinstance(v, dict) and any(v.get(k) is not None for k in ("min", "nom", "max")):
            out.append({"name": name, "label": v.get("label") or "", "unit": v.get("unit") or "mm",
                        **{k: "" if v.get(k) is None else str(v[k]) for k in ("min", "nom", "max")}})
    return out


def synth_check(ext):
    """The perfect answer to the cross-check's second read (ecadlib.crosscheck: only the critical numbers and the pins),
    from the same drawing as the first answer: same dimensions, same pin count (a pad table's own convention), same pins."""
    from .. import crosscheck as CC
    p = ext["package"]
    pkg = {k: copy.deepcopy(p.get(k)) for k in ("name", "package_type", "pin_count")}
    pkg.update(dims=_check_dims(p, CC.CHECK_DIMS), unresolved=[])
    chk = {"package": pkg, "pins": [{"num": q["num"], "name": q["name"]} for q in ext["pins"]], "embedded_instructions": []}
    return _complete(chk, CC.output_schema())


def make_replay(set_name="kicad-v1", out=None):
    """Every case of the set -> its synthetic answer, in one compact gzip JSON (deterministic: same input, same bytes)."""
    data = R.load_set(set_name)
    er = R.load_errata(set_name)                     # a case scored against another KiCad footprint (PCA9557BS) is read as that
    cs = [dict(c, footprint=R.reference_for(c, er)) for c in data["cases"]]
    answers = {c["mpn"]: synth_answer(c, R.reference_numbers(c, er, data["references"])) for c in cs}
    pack = {"meta": {"set": data["meta"]["name"], "set_version": data["meta"].get("version"), "model": MODEL,
                     "about": "SYNTHETIC answers (ecadlib/eval/gate.py synth_answer), not a model's reading",
                     "answers": len(answers)}, "answers": dict(sorted(answers.items())),
            "checks": {k: synth_check(v) for k, v in sorted(answers.items())}}
    out = Path(out or replay_path(set_name))
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(pack, sort_keys=True, separators=(",", ":")).encode()
    with open(out, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
        g.write(raw)
    return out


def load_replay(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _message(model, ext):
    return {"id": "msg_synthetic", "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": json.dumps(ext)}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0}}


def expand(pack, d):
    """Replay pack -> one recording per part in d (the `eval run --replay` layout), with the cross-check's second read."""
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    model, checks = pack["meta"]["model"], pack.get("checks") or {}
    for part, ext in pack["answers"].items():
        url = f"https://example.invalid/{R._safe(part)}.pdf"
        rec = {"part": part, "model": model, "estimate": {"input_tokens": 0, "output_tokens": 0, "usd": 0.0, "how": "synthetic"},
               "job": {"url": url, "where": "BOM", "offset": 0, "prov": {"url": url, "sent_as": "synthetic"}},
               "message": _message(model, ext)}
        if part in checks:
            rec["check"] = {"model": model, "message": _message(model, checks[part])}
        (d / f"{R._safe(part)}.json").write_text(json.dumps(rec), encoding="utf-8")
    return d


class NoNetwork:
    """HTTP stand-in for the gate: every request is refused (and counted); the run must not depend on the network."""
    offline = True

    def __init__(self):
        self.calls, self.log = [], []

    def _no(self, method, url):
        from ..httpcache import Response
        self.calls.append((method, url))
        return Response(0, "", error="eval gate: no network")

    def get(self, url, *a, **kw):
        return self._no("GET", url)

    def post(self, url, *a, **kw):
        return self._no("POST", url)

    def head(self, url, *a, **kw):
        return self._no("HEAD", url)


# ---------------------------------------------------------------- run, baseline, check
def run(set_name="kicad-v1", out=None, replay=None, log=lambda *a: None, ids=None):
    """-> eval report (report.json) of the gate configuration. ids: only these cases (tests; check(subset=True))."""
    import os
    from unittest import mock
    replay = Path(replay or replay_path(set_name))
    tmp = tempfile.TemporaryDirectory(prefix="ecadlib-gate-")
    try:
        out = Path(out) if out else Path(tmp.name) / "run"
        rec = expand(load_replay(replay), Path(tmp.name) / "replay")
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith("ECADLIB_")}
        env["ECADLIB_NO_STORED_KEYS"] = "1"            # no key stored with `ecadlib keys set` either: never a paid call
        http = NoNetwork()
        with mock.patch.dict(os.environ, env, clear=True):
            rep = R.run(set_name, out, replay=rec, sources=SOURCES, ids=ids, offline=True, cache=Path(tmp.name) / "cache", http=http,
                        rules=RU.load({}), log=log)   # DEFAULTS: no ecadlib.toml from the cwd
        rep["meta"]["network_requests"] = len(http.calls)
        return rep
    finally:
        tmp.cleanup()


def baseline(rep):
    s = rep["summary"]
    return {"meta": {"set": rep["meta"]["set"], "set_version": rep["meta"]["set_version"], "sources": rep["meta"]["sources"],
                     "replay": f"ecadlib/eval/replay/{rep['meta']['set']}.json.gz (synthetic)",
                     "how": "python -m ecadlib eval gate --update; review the diff; commit"},
            "overall": {k: s["overall"][k] for k in ("cases", "pass", "rate")},
            "families": {k: {x: f[x] for x in ("cases", "pass", "rate")} for k, f in s["families"].items()},
            "passing": sorted(c["id"] for c in rep["cases"] if c["pass"]),
            "status": {c["id"]: c.get("status") or "" for c in rep["cases"]}}


def dumps(base):
    """The baseline as committed: one line per part under "status", sorted, an empty line after each. git joins two
    changes only when an unchanged line stands between them, so two pull requests that release different parts merge
    (and nothing in the file counts the released parts or says when it was written: both would clash)."""
    head = json.dumps({k: v for k, v in base.items() if k != "status"}, indent=1, sort_keys=True)
    rows = ",\n\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(base["status"].items()))
    return f'{head[:-2]},\n "status": {{\n{rows}\n }}\n}}\n'


def now_released(names, command, path, shown=20):
    """What both checks (this one and the scoreboard) say when parts lost their hold: how many, which, what to do."""
    n = len(names)
    return (f"{n} part{'s' if n != 1 else ''} that a person had to check {'are' if n != 1 else 'is'} now released: "
            + ", ".join(names[:shown]) + (f" and {n - shown} more" if n > shown else "")
            + f". If that is intended run `python -m ecadlib eval {command} --update` and commit "
            + f"ecadlib/eval/baselines/{Path(path).name}; if not, a hold was lost")


NOW_HELD = ("now held, released in the baseline ({n}): {names}. Run `python -m ecadlib eval gate --update` and commit the "
            "file, or nobody is told when that hold is lost again")


def released_words(rep, base):
    """"36 released, 295 held (baseline 36 and 295)": how many parts go out with no person's look, and how many wait."""
    n = lambda st: (sum(v == "ready" for v in st), sum(v != "ready" for v in st))
    a, b = n([c.get("status") for c in rep["cases"]]), n((base.get("status") or {}).values())
    return f"{a[0]} released, {a[1]} held ({f'baseline {b[0]} and {b[1]}' if base.get('status') else 'no list in the baseline'})"


def check(rep, base, tol=0.01, subset=False, allow_unverified=False):
    """-> {"ok", "problems": [...], "fixed": [...], "unverified": [...], "text"}. subset: the run covers only some cases
    (no family rates; baseline cases that are not in the run are skipped). allow_unverified: parts built from the
    read's own numbers that nothing else bears out are listed, and do not fail the gate (they do by default)."""
    problems, lines = [], []
    fams = rep["summary"]["families"]
    for k, b in sorted(base["families"].items() if not subset else ()):
        f = fams.get(k)
        if not f:
            problems.append(f"family {k}: missing from this run (baseline {b['pass']}/{b['cases']})")
            continue
        drop = (b["rate"] or 0) - (f["rate"] or 0)
        flag = "DROP" if drop > tol + 1e-9 else "ok"
        lines.append(f"  {k:<10} {f['pass']:>4}/{f['cases']:<4} {100 * (f['rate'] or 0):6.1f} %   baseline {b['pass']:>4}/{b['cases']:<4} "
                     f"{100 * (b['rate'] or 0):6.1f} %   {flag}")
        if flag == "DROP":
            problems.append(f"family {k}: pass rate {100 * f['rate']:.1f} % < baseline {100 * b['rate']:.1f} % - {100 * tol:.1f} %")
    by = {c["id"]: c for c in rep["cases"]}
    for i in base["passing"]:
        c = by.get(i)
        if c is None and subset:
            continue
        if c is None:
            problems.append(f"{i}: passed in the baseline, missing from this run")
        elif not c["pass"]:
            why = "; ".join(c["errors"][:3]) if c["source"] != "none" else "unresolved: " + "; ".join(c["tried"][-2:])
            problems.append(f"{i}: passed in the baseline, now fails ({c['source']}): {why}")
    # Oliver's rule: built wrong must be 0. A case that was held (failing in the baseline too) and now has a footprint
    # built that is wrong is worse than before, though no pass rate moved (R-LE-2): any built-wrong case fails the gate
    wrong = (rep["summary"].get("outcome") or {}).get("built_wrong") or []
    named = {p.split(":", 1)[0] for p in problems}
    for i in wrong:
        if i in named:                                # already a failure: a baseline pass that now fails
            continue
        c = by.get(i) or {}
        problems.append(f"{i}: built wrong ({c.get('source', '?')}): " + "; ".join((c.get("errors") or [])[:3]))
    # a part built from the read's own land or body, which KiCad's differs from and nothing else bears out, is not
    # proved wrong, and it is not proved right either: 23 parts with every pad wrong came out "built wrong 0" and a
    # green gate (full review 2026-11-23, 4.1). It is kept apart from built wrong, and the gate is not green with one
    unv = [i for i in (rep["summary"].get("outcome") or {}).get("unverified") or []]
    notes = []
    for i in unv:
        c = by.get(i) or {}
        held = "; ".join((c.get("defect_holds") or [])[:2])
        line = (f"{i}: built and unverified ({c.get('source', '?')}; "
                + (f"the release check holds it: {held}" if held else "the release check found no defect in it")
                + "): " + "; ".join((c.get("errors") or [])[:2]))
        if allow_unverified:
            notes.append(line)
        elif i not in {p.split(":", 1)[0] for p in problems}:
            problems.append(line)
    # the other half of the owner's rule: right, OR a person looks at it. Who is held is compared part by part with the
    # committed list; a baseline without one (older than 2026-12-22) knows of no released part, so it is not a pass
    had, status = base.get("status") or {}, {i: c.get("status") or "" for i, c in by.items()}
    freed = [i for i in sorted(status) if status[i] == "ready" and had.get(i) != "ready"]
    kept = [i for i in sorted(status) if status[i] != "ready" and had.get(i) == "ready"]
    if freed:
        problems.append(now_released([i if i in had or not had else f"{i} (new part)" for i in freed], "gate",
                                     baseline_path(rep["meta"]["set"])))
    problems += [f"{i}: in the baseline, missing from this run" for i in sorted(set(had) - set(status) - set(base["passing"]))
                 if not subset]
    was = set(base["passing"])
    fixed =sorted(c["id"] for c in rep["cases"] if c["pass"] and c["id"] not in was)
    o, bo = rep["summary"]["overall"], base["overall"]
    head = f"eval gate {rep['meta']['set']}: {released_words(rep, base)}; {o['pass']}/{o['cases']} pass (baseline {bo['pass']}/{bo['cases']}), " \
           f"{rep['meta']['wall_s']} s, network requests {rep['meta'].get('network_requests', '?')}"
    text = [head] + lines
    if kept:
        text.append(NOW_HELD.format(n=len(kept), names=", ".join(kept)))
    if fixed:
        text.append(f"newly passing ({len(fixed)}; `ecadlib eval gate --update` locks them in): " + ", ".join(fixed))
    text.append(f"built wrong {len(wrong)}, unverified {len(unv)}")
    if notes:
        text += [f"UNVERIFIED ({len(notes)}; allowed by --allow-unverified, not proved right):"] + [f"  {p}" for p in notes]
    text += ([f"FAIL ({len(problems)}):"] + [f"  {p}" for p in problems]) if problems else [
        "OK: no family dropped, no passing case broke, no hold lost, nothing built wrong"
        + (", nothing unverified" if not unv else f"; {len(unv)} unverified part{'s' if len(unv) != 1 else ''} allowed")]
    return {"ok": not problems, "problems": problems, "fixed": fixed, "newly_released": freed, "newly_held": kept,
            "built_wrong": sorted(wrong), "unverified": sorted(unv),
            "unverified_allowed": bool(allow_unverified and unv), "text": "\n".join(text)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib eval gate", description=__doc__.split("\n")[0])
    ap.add_argument("--set", default="kicad-v1")
    ap.add_argument("--baseline", help="baseline file (default ecadlib/eval/baselines/<set>.json)")
    ap.add_argument("--replay", help="replay pack (default ecadlib/eval/replay/<set>.json.gz)")
    ap.add_argument("--tol", type=float, default=0.01, help="allowed drop of a family's pass rate (fraction, default 0.01)")
    ap.add_argument("--update", action="store_true", help="rewrite the baseline from this run")
    ap.add_argument("--make-replay", action="store_true", help="rebuild the replay pack from the set and the standard table")
    ap.add_argument("--allow-unverified", action="store_true",
                    help="do not fail for parts built from the read's own land or body that nothing else bears out "
                         "(they are still listed; by default one such part fails the gate)")
    ap.add_argument("-o", "--out", help="keep the run's report and library here")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.make_replay:
        p = make_replay(a.set, a.replay)
        print(f"replay pack: {p} ({load_replay(p)['meta']['answers']} answers)")
        return 0
    bp = Path(a.baseline or baseline_path(a.set))
    if a.baseline and not a.update and not bp.exists():
        # a mistyped --baseline wrote a new baseline from this run and passed (R-LE-5): creating one is asked for
        print(f"ecadlib eval gate: baseline {bp} does not exist; check the path, or add --update to create it from "
              "this run", file=sys.stderr)
        return 2
    t0 = time.time()
    from .. import term as TM
    with TM.working(f"the {a.set} accuracy set (offline)"):
        rep = run(a.set, a.out, a.replay)
    if a.update or not bp.exists():
        bp.parent.mkdir(parents=True, exist_ok=True)
        new = baseline(rep)
        bp.write_text(dumps(new), encoding="utf-8")
        o = rep["summary"]["overall"]
        print(f"baseline written: {bp} ({released_words(rep, new).split(' (')[0]}; {o['pass']}/{o['cases']} pass, {time.time() - t0:.1f} s)")
        return 0
    res = check(rep, json.loads(bp.read_text(encoding="utf-8")), a.tol, allow_unverified=a.allow_unverified)
    if a.json:
        print(json.dumps({k: v for k, v in res.items() if k != "text"}, indent=1))
    else:
        print_result(rep, json.loads(bp.read_text(encoding="utf-8")), res)
    return 0 if res["ok"] else 1


def print_result(rep, base, res, t=None):
    """Terminal view: the outcome first, a row per package family against the baseline, then what broke."""
    from .. import term as TM
    t = t or TM.Term()
    o, bo = rep["summary"]["overall"], base["overall"]
    t.write(t.bold(f"Accuracy gate {rep['meta']['set']}: " + ("passed" if res["ok"] else "FAILED")
                   + f" - {released_words(rep, base)}; {o['pass']}/{o['cases']} parts right (baseline {bo['pass']}/{bo['cases']}), "
                   f"built wrong {len(res.get('built_wrong') or [])}, unverified {len(res.get('unverified') or [])}, "
                   f"{rep['meta']['wall_s']} s"))
    rows = []
    for k, b in sorted(base["families"].items()):
        f = rep["summary"]["families"].get(k)
        if not f:
            continue
        drop = any(p.startswith(f"family {k}:") for p in res["problems"])
        rows.append([t.status("held" if drop else "ready", "dropped" if drop else "ok"), k,
                     f"{f['pass']}/{f['cases']}", f"{100 * (f['rate'] or 0):.1f} %", t.dim(f"baseline {100 * (b['rate'] or 0):.1f} %")])
    if not t.quiet:
        t.table(rows, right=(2, 3))
    if R.names_line(rep["summary"]):
        t.write("  " + R.names_line(rep["summary"]))
    t.detail(f"  network requests (all refused, as they should be): {rep['meta'].get('network_requests', '?')}")
    if res["newly_held"]:
        t.write("  " + NOW_HELD.format(n=len(res["newly_held"]), names=", ".join(res["newly_held"])))
    if res["fixed"]:
        t.write(f"  newly passing ({len(res['fixed'])}): " + ", ".join(res["fixed"]))
    for p in res["problems"]:
        t.write(f"  {t.status('failed', 'broke')}  {p}")
    if res.get("unverified_allowed"):
        t.write(f"  {len(res['unverified'])} unverified (built from the read's own numbers, not proved right; allowed by "
                "--allow-unverified): " + ", ".join(res["unverified"]))
    nxt = []
    if res["problems"]:
        nxt.append(("ecadlib eval gate -o /tmp/gate", "keep the run's report and library to look at"))
    if res["fixed"]:
        nxt.append(("ecadlib eval gate --update", "lock the newly passing parts into the baseline; review the diff"))
    if nxt and not t.quiet:
        t.write("next:")
        t.table([[c, f"# {w}"] for c, w in nxt])


if __name__ == "__main__":
    sys.exit(main())
