"""Real-part scoreboard: REAL recorded datasheet reads replayed through the real checks and build (`ecadlib eval scoreboard`).

    ecadlib eval scoreboard              run and check against ecadlib/eval/baselines/realparts-<set>.json (exit 1 on a break)
    ecadlib eval scoreboard --update     run and rewrite the baseline (commit it: a deliberate change is one reviewed diff)
    ecadlib eval scoreboard --pdfs DIR   also give the checks the datasheet PDFs (found in DIR by SHA-256): report only
    ecadlib eval scoreboard --fetch-pdfs fetch the PDFs from the BOM's links first (SHA-256 checked; skipped offline)

What it is, next to the accuracy gate (gate.py): the gate replays SYNTHETIC perfect answers, so it measures the
pipeline, never a reading. The scoreboard replays what your assistant (Claude sub-agents, the free MCP route) really
answered for a real BOM: ecadlib/eval/realparts/<set>/ holds the BOM, every recorded read (first read, the wider read
that replaced it when it asked for more pages, the second read of the cross-check, the pin drawing read) with the page
numbers it was given, and each datasheet's URL, SHA-256, size and page count. No PDF and no PDF text is committed.

Two passes, both offline (every HTTP request refused and counted, no keys, default rules):
  A  as shipped: the first read, its second read and the pin drawing read, through the cross-check and the release
     rules ([datasheet] agreeing_reads = release). This is what a user gets.
  B  the first read alone ([datasheet] cross_check = off, no second read): was the first read right?

Each part's built footprint and symbol are scored against its truth (realparts/<set>/truth.json):
  * kicad: KiCad's library footprint (pad numbers, centres, sizes, drills) and symbol (pin numbers, names) of the same
    part or package, at pinned commits of the KiCad libraries;
  * unverified: no KiCad footprint of the part; written from the datasheet by the assistant and marked so;
  * none: not scored.
Right means, with score.py's tolerances (score.TOL): the same pad count and numbering; every pad centre within 0.05 mm
and size within 0.10 mm (drill within 0.05 mm) after the best shift (and quarter turn) of the whole footprint; the pitch
within 0.01 mm; pin 1 where KiCad's is (a mirror image fails); the symbol's pin numbers the same and, where the truth
names pins, 80 % of the names the same with none on the wrong pin. The names that differ all the same are said ("right,
2 names differ"), and so are the names on pins KiCad leaves unnamed ("not checked"). Courtyard, origin and a turn of
the whole footprint are reported, not scored (a courtyard is house style; a turned footprint is placed turned).

Outcomes, part by part (released = nothing holds it but a missing optional Python package, e.g. olefile):
  released and right | released and WRONG (the costly one) | held, read right (a false hold) |
  held, read wrong (a right hold) | not built | unscored (no truth)
Every part also says whether its second read agreed, and whether the first read alone was right (pass B).

A third pass builds the baits (bait.py): made-up parts that are wrong on purpose, one for each of the main rules that
hold a part (every rule: tests/test_hold_matrix.py). The first line printed says how many are held ("bait held 22 of
22"). They are not in the set's numbers, and no baseline takes a released one: the check fails until its rule is back.

The check fails when a bait is released or is no longer held for what is wrong with it. It also fails when a part
released and right in the baseline is now built wrong, a part is now released and wrong that was not in the baseline, or
a part that a person had to check (held or not built in the baseline) is now released, right or not: that is a hold
gone, and a person says so with `--update`, which puts it in the pull request's diff. A part or a bait of the baseline
that this run does not have fails it too (a check that lost its parts would pass with none). Other changes are listed;
`--update` locks them in. With PDFs the run is a report only (the baseline is the no-PDF run, the one CI makes)."""
import argparse, contextlib, gzip, hashlib, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

from .. import rules as RU
from . import runner as R, score as S

HERE = Path(__file__).parent
SETS, BASELINES = HERE / "realparts", HERE / "baselines"
DEFAULT_SET = "e2e-1212"
SOURCES = ["standard", "datasheet"]          # kicad is the truth; easyeda needs the network
ENV_HOLD = re.compile(r"Python package \S+ is not installed")
NOT_SCORED = set(S.INFO_ONLY) | {"courtyard"}
OUTCOMES = ("released_right", "released_wrong", "held_right", "held_wrong", "not_built", "unscored")
WORDS = {"released_right": "released, right", "released_wrong": "released, WRONG", "held_right": "held, read right",
         "held_wrong": "held, read wrong", "not_built": "not built", "unscored": "built, no truth"}


def baseline_path(set_name=DEFAULT_SET):
    return BASELINES / f"realparts-{set_name}.json"


def load(set_name=DEFAULT_SET):
    d = SETS / set_name
    if not d.is_dir():
        raise SystemExit(f"ecadlib eval scoreboard: no set {set_name!r} (sets: "
                         + ", ".join(sorted(p.name for p in SETS.iterdir() if p.is_dir())) + ")")
    with gzip.open(d / "reads.json.gz", "rt", encoding="utf-8") as f:
        reads = json.load(f)
    return {"dir": d, "bom": d / "bom.csv", "reads": reads, "truth": json.loads((d / "truth.json").read_text(encoding="utf-8"))}


def _key(s):
    return re.sub(r"\s+", "", str(s or "")).upper()


# ---------------------------------------------------------------- recordings
def _message(ans):
    """A recorded answer in the Messages API shape the reader validates, marked as your assistant's."""
    return {"id": "assistant", "type": "message", "role": "assistant", "model": "assistant", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": json.dumps(ans)}], "usage": {"input_tokens": 0, "output_tokens": 0},
            "ecadlib": {"reader": "assistant"}}


def first_read(p):
    """The read the build uses: the last first / wider read (a wider read replaces a first read that asked for more pages)."""
    firsts = [r for r in p["reads"] if r["kind"] in ("first", "wider")]
    return firsts[-1] if firsts else None


def recordings(pack, d, second=True):
    """Reads pack -> one `eval run --replay` recording per part in d (reader = "assistant": its second read and pin
    drawing read replay as your assistant's, never as an independent source). second=False: the first read only."""
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    for part, p in pack["parts"].items():
        f = first_read(p)
        if f is None:
            continue
        prov = {"url": p["url"], "where": "BOM", "sha256": p["pdf"]["sha256"], "bytes": p["pdf"]["bytes"],
                "pages": f["pages_sent"], "sent_as": "base64"}
        rec = {"part": part, "model": "assistant", "reader": "assistant",
               "job": {"url": p["url"], "where": "BOM", "offset": f["pages"] or 0, "prov": prov}, "message": _message(f["answer"])}
        if second:
            for kind, key in (("check", "check"), ("pins", "pins"), ("pads", "pads")):
                got = [r for r in p["reads"] if r["kind"] == kind]
                if got:
                    rec[key] = {"model": "assistant", "message": _message(got[-1]["answer"])}
        (d / f"{R._safe(part)}.json").write_text(json.dumps(rec), encoding="utf-8")
    return d


# ---------------------------------------------------------------- PDFs (optional)
def find_pdfs(pack, folder):
    """{part: path} of the PDFs in folder whose SHA-256 is a recorded read's."""
    want = {p["pdf"]["sha256"]: part for part, p in pack["parts"].items()}
    got = {}
    for f in sorted(Path(folder).rglob("*")):
        if f.is_file() and f.suffix.lower() == ".pdf":
            h = hashlib.sha256(f.read_bytes()).hexdigest()
            if h in want:
                got[want[h]] = f
    return got


def fetch_pdfs(pack, folder, http=None, log=print):
    """Download each part's PDF from its recorded link into folder, kept only when its SHA-256 is the recorded one.
    Offline, or a link that now gives other bytes: a printed line, and that part runs without its PDF."""
    import requests
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    have = find_pdfs(pack, folder)
    for part, p in pack["parts"].items():
        if part in have:
            continue
        try:
            r = (http or requests).get(p["url"], timeout=60)
            data = r.content if getattr(r, "status_code", 0) == 200 else None
        except Exception as e:                        # offline: no network at all
            log(f"  scoreboard: {part}: PDF not fetched ({type(e).__name__}): skipped, runs without it")
            continue
        if data is None:
            log(f"  scoreboard: {part}: PDF not fetched (HTTP {getattr(r, 'status_code', '?')}): skipped, runs without it")
        elif hashlib.sha256(data).hexdigest() != p["pdf"]["sha256"]:
            log(f"  scoreboard: {part}: the link now gives a different PDF (SHA-256 differs): skipped, runs without it")
        else:
            (folder / f"{R._safe(part)}.pdf").write_bytes(data)
    return find_pdfs(pack, folder)


# ---------------------------------------------------------------- one pass
@contextlib.contextmanager
def _no_keys():
    from unittest import mock
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith("ECADLIB_")}
    env["ECADLIB_NO_STORED_KEYS"] = "1"                # no key stored with `ecadlib keys set` either: never a paid call
    with mock.patch.dict(os.environ, env, clear=True):
        yield


def run_pass(data, out, first_only=False, pdfs=None, log=lambda *a: None):
    """One pass over the set in out (lib/, cache/, rec/) -> (items, network requests, seconds)."""
    from .. import librarian as L
    from .gate import NoNetwork
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    rec = recordings(data["reads"], out / "rec", second=not first_only)
    cache = out / "cache"
    for part, f in (pdfs or {}).items():               # where EvalReader._replay_pdf looks: the download cache's copy
        url = data["reads"]["parts"][part]["url"]
        (cache / "datasheets").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, cache / "datasheets" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".pdf"))
    bom = out / "bom.csv"
    shutil.copyfile(data["bom"], bom)
    rules = RU.load({})                                # DEFAULTS: no ecadlib.toml from the cwd
    ds = dict(rules["datasheet"], handoff="off")
    if first_only:
        ds.update(cross_check="off", pin_drawing_check="off")
    rules["datasheet"] = ds
    http = NoNetwork()
    lib = out / "lib"
    t0 = time.time()
    with _no_keys():
        reader = R.EvalReader(lib, cache, None, rules, http, replay=rec, log=lambda *a: None)
        items = L.run(bom, [], lib, sources=SOURCES, refresh=[], offline=True, cache=cache, http=http, api_key=None,
                      log=lambda *a: None, gen_step=False, rules=rules, reader=reader)
    return items, len(http.calls), time.time() - t0


# ---------------------------------------------------------------- scoring
def built_pins(lib, item):
    """[(num, name)] of the built symbol, from the build recipe written next to its .SchLib (altium_native: the same
    symbol, readable with no olefile), one pin per number as runner._symbol_pins reads the .SchLib. None: no symbol."""
    from .. import altium_native as AN
    sf = (item.get("symbol") or {}).get("file")
    rp = Path(lib) / f"{sf}{AN.EXT}" if sf else None
    if not rp or not rp.is_file():
        return None
    syms = AN._recipe_items(rp)
    if not syms:
        return None
    pins = {}
    for p in next(iter(syms.values()))["pins"]:
        got = pins.setdefault(p["num"], [])
        if p["name"] not in got:
            got.append(p["name"])
    return [(n, nm) for n, names in pins.items() for nm in names]


def built_footprint(lib, item):
    from .. import footprint_bench as FB
    fp = (item.get("footprint") or {}).get("kicad_mod")
    f = Path(lib) / fp if fp else None
    return (f, FB.numbers(f.read_text(encoding="utf-8"))) if f and f.is_file() else (None, None)


def score_item(lib, item, truth):
    """-> {"built", "right" (None: no truth), "errors", "fields"} of one built part against its truth."""
    f, mine = built_footprint(lib, item)
    pins = built_pins(lib, item)
    built = mine is not None or pins is not None
    fpt, syt = truth.get("footprint") or {}, truth.get("symbol") or {}
    if not built or (fpt.get("truth", "none") == "none" and syt.get("truth", "none") == "none"):
        return {"built": built, "right": None, "errors": [], "fields": {}, "kicad_mod": str(f) if f else ""}
    ref_pins = [tuple(p) for p in syt["pins"]] if syt.get("truth", "none") != "none" else None

    def against(pads, rp):
        if pads is None:
            return S.score_symbol(pins, rp)
        return S.score(mine, {"pads": pads, "courtyard": []}, pins, rp)["fields"]

    def errs(fields):
        return [f"{k}: {v['error']}" for k, v in fields.items() if not v["ok"] and k not in NOT_SCORED]

    fields = against(fpt["pads"] if fpt.get("truth", "none") != "none" else None, ref_pins)
    errors, by = errs(fields), "kicad" if fpt.get("truth") == "kicad" else fpt.get("truth", "none")
    ml = truth.get("maker_land")
    if errors and ml:                                  # the datasheet's own land (and numbering), where KiCad's differs
        mf = against(ml["pads"], [tuple(p) for p in ml["pins"]] if ml.get("pins") else ref_pins)
        if not errs(mf):
            fields, errors, by = mf, [], "maker land"
    return {"built": True, "right": not errors, "right_by": by if not errors else "", "errors": errors, "fields": fields,
            "kicad_mod": str(f) if f else ""}


def _holds(item):
    holds = [str(h) for h in item.get("hold_reasons") or []]
    return [h for h in holds if not ENV_HOLD.search(h)], [h for h in holds if ENV_HOLD.search(h)]


def released(item):
    """Ready, or held only because an optional Python package is missing here (the file check it would run)."""
    defect, env = _holds(item)
    return item.get("status") == "ready" or (item.get("status") == "held" and bool(env) and not defect)


def second_read(item, p):
    """none (no second read recorded) | agreed | disagreed | the cross-check's own word (skipped: not compared)."""
    if not p or not any(r["kind"] == "check" for r in p["reads"]):
        return "none"
    st = (item.get("cross_check") or {}).get("status") or "not run"
    return {"self-checked": "agreed", "agreed": "agreed", "disagreed": "disagreed"}.get(st, st)


def outcome(sc, rel):
    if not sc["built"]:
        return "not_built"
    if sc["right"] is None:
        return "unscored"
    return ("released_" if rel else "held_") + ("right" if sc["right"] else "wrong")


def parser_load(path):
    """A built .kicad_mod read back through ecadlib's own s-expression parser: '' when it parses as a footprint with
    pads, else why not (real KiCad loads them in CI: tests/test_scoreboard.py)."""
    from .. import sexpr, footprint_bench as FB
    try:
        t = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    except Exception as e:
        return f"does not parse: {e}"
    if not (isinstance(t, list) and t and t[0] in ("footprint", "module")):
        return "not a footprint"
    return "" if FB.numbers(Path(path).read_text(encoding="utf-8"))["pads"] else "no pads"


def run(set_name=DEFAULT_SET, out=None, pdfs=None, log=lambda *a: None):
    """-> report {"meta", "bait": [row], "parts": [row], "totals"}. out: keep the passes' libraries (A/, B/, bait/)
    there."""
    from . import bait as BT
    data = load(set_name)
    tmp = tempfile.TemporaryDirectory(prefix="ecadlib-scoreboard-")
    try:
        root = Path(out) if out else Path(tmp.name)
        t0 = time.time()
        a, net_a, wall_a = run_pass(data, root / "A", pdfs=pdfs, log=log)
        b, net_b, wall_b = run_pass(data, root / "B", first_only=True, pdfs=pdfs, log=log)
        rows = rows_of(data, root, a, b)
        baits = BT.run(root / "bait")
        rep = {"meta": {"set": set_name, "sources": SOURCES, "tolerances": dict(S.TOL), "not_scored": sorted(NOT_SCORED),
                        "pdfs": sorted(pdfs or {}), "network_requests": net_a + net_b,
                        "wall_s": round(time.time() - t0, 1), "pass_s": [round(wall_a, 1), round(wall_b, 1)]},
               "bait": baits, "parts": rows, "totals": totals(rows)}
        if out:
            (root / "scoreboard.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
        return rep
    finally:
        tmp.cleanup()


def rows_of(data, root, a, b):
    import csv
    truth, reads = data["truth"]["parts"], data["reads"]["parts"]
    by_a = {_key(_mpn(it)): it for it in a}
    by_b = {_key(_mpn(it)): it for it in b}
    by_part = {_key(k): (k, v) for k, v in reads.items()}
    rows = []
    with open(data["bom"], newline="", encoding="utf-8") as f:
        bom = list(csv.DictReader(f))
    for r in bom:
        ref, mpn = r["Designator"], r["Mfr. Part #"]
        t = truth.get(ref) or {}
        it, itb = by_a.get(_key(mpn)) or {}, by_b.get(_key(mpn)) or {}
        part, p = by_part.get(_key(mpn), (None, None))
        sc = score_item(root / "A" / "lib", it, t)
        scb = score_item(root / "B" / "lib", itb, t)
        rel = released(it)
        cc = it.get("cross_check") or {}
        defect, _ = _holds(it)
        differ, unchecked = S.names_open(sc["fields"])
        lf = parser_load(sc["kicad_mod"]) if sc["kicad_mod"] else ""
        rows.append({"ref": ref, "mpn": mpn, "read": bool(p), "outcome": outcome(sc, rel), "right": sc["right"],
                     "right_by": sc.get("right_by", ""), "errors": sc["errors"], "names_differ": differ,
                     "names_not_checked": unchecked, "status": it.get("status", ""), "released": rel,
                     "source": ((it.get("source") or {}).get("footprint") or "none").split(":")[0],
                     "released_on": cc.get("released_on") or "", "cross_check": cc.get("status") or "",
                     "second_read": second_read(it, p), "holds": defect,
                     "first_read": ({"built": scb["built"], "right": scb["right"], "right_by": scb.get("right_by", ""), "errors": scb["errors"],
                                     "source": ((itb.get("source") or {}).get("footprint") or "none").split(":")[0]} if p else None),
                     "truth": {"footprint": (t.get("footprint") or {}).get("truth", "none"),
                               "symbol": (t.get("symbol") or {}).get("truth", "none")},
                     "kicad_mod": Path(sc["kicad_mod"]).name if sc["kicad_mod"] else "", "parser_load": lf})
    return rows


def _mpn(it):
    return next((p["value"] for p in it.get("parameters", []) if p["name"] == "Manufacturer Part Number"), it.get("name", ""))


def totals(rows):
    t = {k: sum(1 for r in rows if r["outcome"] == k) for k in OUTCOMES}
    t["parts"] = len(rows)
    two = [r for r in rows if r["released"] and r["released_on"] == "agreeing reads" and r["outcome"] != "not_built"]
    t["released_on_agreeing_reads"] = {"parts": len(two), "wrong": sum(1 for r in two if r["right"] is False),
                                       "unscored": sum(1 for r in two if r["right"] is None)}
    sr = {}
    for r in rows:
        if not r["read"]:
            continue
        fr = r["first_read"] or {}
        k = "first read " + ("not built" if not fr.get("built") else "unscored" if fr.get("right") is None
                             else "right" if fr["right"] else "wrong")
        sr.setdefault(r["second_read"], {}).setdefault(k, 0)
        sr[r["second_read"]][k] += 1
    t["second_read"] = sr
    t["right_by_maker_land"] = [r["ref"] for r in rows if r["right"] and r["right_by"] == "maker land"]
    t["truth"] = {k: sum(1 for r in rows if r["truth"]["footprint"] == k) for k in ("kicad", "unverified", "none")}
    t["parser_load_failures"] = [f"{r['ref']} {r['kicad_mod']}: {r['parser_load']}" for r in rows if r["parser_load"]]
    return t


# ---------------------------------------------------------------- baseline, check
def baseline(rep):
    """What is committed: each part on its own. No counts and no date, which every pull request that changes any part
    would change (two of them would not merge, or merge into a wrong count): the run prints the counts."""
    return {"meta": {"set": rep["meta"]["set"], "how": "python -m ecadlib eval scoreboard --update; review the diff; commit",
                     "what": "no PDFs given (the run CI makes)"},
            "baits": sorted(r["bait"] for r in rep.get("bait") or ()),
            "parts": {r["ref"]: {"mpn": r["mpn"], "outcome": r["outcome"], "released": r["released"],
                                 "second_read": r["second_read"], "released_on": r["released_on"],
                                 "first_read_right": (r["first_read"] or {}).get("right")} for r in rep["parts"]}}


def dumps(base):
    return json.dumps(base, indent=1, sort_keys=True) + "\n"


def check(rep, base):
    """-> {"ok", "problems", "changes"}: a problem is a bait that is not held for what is wrong with it (bait.problems),
    a part released and right in the baseline now built wrong, a part now released and wrong that was not before, or
    one the baseline does not list as released that now is (its hold is gone: not told by its outcome alone, "built, no
    truth" is said of both). Every other difference is a change (`--update` locks it in)."""
    from .bait import problems as bait_problems
    from .gate import now_released
    problems, changes = bait_problems(rep.get("bait") or ()), []
    now, old = {r["ref"]: r for r in rep["parts"]}, base["parts"]
    gone = "in the baseline, not in this run: if it was taken out on purpose, run `python -m ecadlib eval scoreboard --update`"
    problems += [f"bait {b!r}: {gone}" for b in sorted(set(base.get("baits") or ()) - {r["bait"] for r in rep.get("bait") or ()})]
    out = lambda x: x.get("released", x["outcome"].startswith("released_"))     # (an older baseline has the outcome only)
    freed = [ref for ref in sorted(now) if out(now[ref]) and not (ref in old and out(old[ref]))]
    if freed:
        before = lambda ref: WORDS[old[ref]["outcome"]] if ref in old else "new part"
        problems.append(now_released([f"{ref} {now[ref]['mpn']} ({before(ref)} -> {WORDS[now[ref]['outcome']]})" for ref in freed],
                                     "scoreboard", baseline_path(rep["meta"]["set"])))
    for ref, b in sorted(old.items()):
        r = now.get(ref)
        if r is None:
            problems.append(f"{ref} {b['mpn']}: {gone}")
            continue
        if b["outcome"] == "released_right" and r["right"] is False:
            problems.append(f"{ref} {r['mpn']}: released and right in the baseline, now {WORDS[r['outcome']]}: "
                            + "; ".join(r["errors"][:3]))
        elif r["outcome"] == "released_wrong" and b["outcome"] != "released_wrong":
            problems.append(f"{ref} {r['mpn']}: now released and WRONG (baseline: {WORDS[b['outcome']]}): "
                            + "; ".join(r["errors"][:3]))
        elif ref not in freed and (r["outcome"], out(r)) != (b["outcome"], out(b)):
            changes.append(f"{ref} {r['mpn']}: {WORDS[b['outcome']]} -> {WORDS[r['outcome']]}"
                           + (", now held" if out(b) and not out(r) else ""))
        fr = (r["first_read"] or {}).get("right")
        if fr != b.get("first_read_right"):
            changes.append(f"{ref} {r['mpn']}: first read alone {_rw(b.get('first_read_right'))} -> {_rw(fr)}")
        if r["second_read"] != b.get("second_read"):
            changes.append(f"{ref} {r['mpn']}: second read {b.get('second_read')} -> {r['second_read']}")
    for ref in sorted(set(now) - set(old) - set(freed)):
        changes.append(f"{ref} {now[ref]['mpn']}: new part, {WORDS[now[ref]['outcome']]}")
    return {"ok": not problems, "problems": problems, "changes": changes}


def _rw(v):
    return "not built" if v is None else "right" if v else "wrong"


# ---------------------------------------------------------------- terminal
def table(rep):
    head = ["ref", "part", "built from", "outcome", "2nd read", "1st read alone", "why"]
    names = lambda r: S.names_words(len(r.get("names_differ") or ()), len(r.get("names_not_checked") or ())) if r["right"] else ""
    rows = []
    for r in rep["parts"]:
        fr = r["first_read"]
        why = r["errors"][0] if r["errors"] else ("; ".join(h.split(":")[0] + ": " + h.split(":", 1)[1].strip()[:50]
                                                             for h in r["holds"][:1]) if r["holds"] else "")
        rows.append([r["ref"], r["mpn"][:22], r["source"], WORDS[r["outcome"]] + (" *" if r["right_by"] == "maker land" else "") + names(r),
                     r["second_read"] + (" (released on 2 reads)" if r["released"] and r["released_on"] == "agreeing reads" else ""),
                     "-" if fr is None else (_rw(fr["right"]) + (" *" if fr.get("right_by") == "maker land" else "")) if fr["built"] else "not built",
                     why[:70]])
    w = [max(len(str(x[i])) for x in rows + [head]) for i in range(len(head))]
    fmt = lambda x: "  ".join(str(v).ljust(w[i]) for i, v in enumerate(x)).rstrip()
    return "\n".join([fmt(head), fmt(["-" * n for n in w])] + [fmt(x) for x in rows])


def summary_lines(rep):
    t = rep["totals"]
    two = t["released_on_agreeing_reads"]
    out = [f"Real-part scoreboard {rep['meta']['set']}: {t['parts']} parts, {rep['meta']['wall_s']} s, "
           f"network requests {rep['meta']['network_requests']} (all refused)"
           + (f", PDFs given for {len(rep['meta']['pdfs'])} parts" if rep["meta"]["pdfs"] else ", no PDFs"),
           "  " + ", ".join(f"{WORDS[k]} {t[k]}" for k in OUTCOMES),
           f"  released on two agreeing reads of your assistant: {two['parts']}, of them wrong {two['wrong']}"
           + (f", unscored {two['unscored']}" if two["unscored"] else ""),
           "  second read vs the first read alone: " + "; ".join(
               f"{k}: " + ", ".join(f"{n} {w}" for w, n in sorted(v.items())) for k, v in sorted(t["second_read"].items())),
           f"  * right by the datasheet's own recommended land (KiCad's differs): {', '.join(t['right_by_maker_land']) or 'none'}",
           f"  truth: KiCad library {t['truth']['kicad']}, unverified (from the datasheet) {t['truth']['unverified']}, "
           f"none {t['truth']['none']}"]
    right = [r for r in rep["parts"] if r["right"]]
    for key, what in (("names_differ", "pin names of right parts that differ from KiCad's (up to 20 % may)"),
                      ("names_not_checked", "pin names of right parts on pins KiCad leaves unnamed (not checked)")):
        got = [f"{r['ref']} {len(r[key])}" for r in right if r.get(key)]
        out.append(f"  {what}: {', '.join(got) or 'none'}")
    if t["parser_load_failures"]:
        out.append("  built footprints that do not load: " + "; ".join(t["parser_load_failures"]))
    return out


def main(argv=None):
    from .bait import headline, problems as bait_problems
    ap = argparse.ArgumentParser(prog="ecadlib eval scoreboard", description=__doc__.split("\n")[0])
    ap.add_argument("--set", default=DEFAULT_SET, help=f"set under ecadlib/eval/realparts (default {DEFAULT_SET})")
    ap.add_argument("--baseline", help="baseline file (default ecadlib/eval/baselines/realparts-<set>.json)")
    ap.add_argument("--update", action="store_true", help="rewrite the baseline from this run")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pdfs", metavar="DIR", help="datasheet PDFs on this machine (matched by SHA-256): report only")
    g.add_argument("--fetch-pdfs", metavar="DIR", nargs="?", const="out/eval/scoreboard-pdfs",
                   help="fetch the PDFs from the BOM's links into DIR (SHA-256 checked; skipped offline): report only")
    ap.add_argument("-o", "--out", help="keep both passes' libraries and scoreboard.json here")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    data = load(a.set)
    pdfs = None
    if a.pdfs:
        pdfs = find_pdfs(data["reads"], a.pdfs)
    elif a.fetch_pdfs:
        pdfs = fetch_pdfs(data["reads"], a.fetch_pdfs)
    if pdfs is not None:
        print(f"scoreboard: PDFs for {len(pdfs)} of {len(data['reads']['parts'])} read parts"
              + ("" if pdfs else ": none found, the run is the no-PDF one"))
    rep = run(a.set, a.out, pdfs)
    bp = Path(a.baseline or baseline_path(a.set))
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    else:
        print(headline(rep["bait"]))
        print()
        print(table(rep))
        print()
        print("\n".join(summary_lines(rep)))
    if pdfs:
        print("with PDFs: a report only, not checked against the baseline (the no-PDF run)")
        return 0
    if a.update or not bp.exists():
        bp.parent.mkdir(parents=True, exist_ok=True)
        bp.write_text(dumps(baseline(rep)), encoding="utf-8")
        print(f"baseline written: {bp}")
        for p in bait_problems(rep["bait"]):           # (no baseline makes this right)
            print(f"  broke   {p}")
        return 1 if bait_problems(rep["bait"]) else 0
    res = check(rep, json.loads(bp.read_text(encoding="utf-8")))
    print(("scoreboard check: passed" if res["ok"] else "scoreboard check: FAILED") + f" against {bp.name}")
    for p in res["problems"]:
        print(f"  broke   {p}")
    for c in res["changes"]:
        print(f"  changed {c}")
    if res["changes"] and res["ok"]:
        print("  (changes do not fail the check; `ecadlib eval scoreboard --update` locks them in: review the diff)")
    if rep["totals"]["parser_load_failures"]:
        print("  FAILED: built footprints that do not load")
        return 1
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
