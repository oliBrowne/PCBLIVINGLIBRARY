"""How often does a new user get the right datasheet? Downloads every part's datasheet into a new, empty cache, the way a
read would (the part's links in order, the maker's own patterns, the Internet Archive, a separate package drawing), and
says per part what happened. No model is asked, nothing is billed, no web search, nobody is asked to save a file.

    python -m ecadlib triage my_bom.csv --providers digikey,mouser -o out/cold/triage      (a BOM: its links, once)
    python scripts/datasheet_coldstart.py out/cold/triage.csv -o out/cold/run1
    python scripts/datasheet_coldstart.py path/to/a/librarian/output -o out/cold/run1       (a finished run's folder)

A finished run's folder also gives the KiCad symbols' links and which parts wanted a datasheet (--all: every part).
Writes OUT/parts.jsonl (one line a part, as it goes), OUT/parts.csv and OUT/summary.json. OUT must be new; --resume goes on
with one that was stopped. --limit N, --only MPN (repeatable). Sites differ by machine: say which one ran it.

outcome     pdf          a PDF that names the part, or whose text cannot tell (names: "can't tell")
            archive      the same, from the Internet Archive's copy
            other_maker  only another maker's sheet (often the KiCad symbol's link)
            unnamed      only a PDF that does not name the part (a series sheet, or the wrong one)
            no_link      no link known
            blocked      links, but a site refused or did not answer
            wrong        links, but only notices or other documents
            dead         links, but gone or not a PDF"""
import argparse, csv, json, re, sys, time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ecadlib import datasheet as D, ds_archive as AR, ds_route as DR, maker_links as ML, outline_docs as OD  # noqa: E402

RULES = {"datasheet": {"reader": "api", "folder": "", "download": "auto", "handoff": "off", "archive": True,
                       "web_search": False, "web_search_package": False, "cross_check": "off"}}
FIELDS = ["mpn", "maker", "outcome", "source", "rank", "links", "way", "names", "pages", "site", "url", "sibling",
          "drawing_docs", "drawing_docs_missing", "wrong_docs", "seconds", "tried"]
WANTED = re.compile(r"datasheet: (?!off)|AssistantPending|no datasheet URL known|pin (?:table|drawing) on page|'s pin table")


def parts(src, everything=False):
    """[(row of the triage, the KiCad symbol's / EasyEDA's link found)] from a triage.csv or a run's output folder."""
    src, found, wanted = Path(src), {}, None
    if src.is_dir():
        plan = json.loads((src / "plan.json").read_text(encoding="utf-8"))
        state = json.loads((src / "librarian_state.json").read_text(encoding="utf-8"))
        state, wanted = state.get("parts", state), set()
        for e in plan:
            mpn = next((p["value"] for p in e.get("parameters", []) if p["name"] == "Manufacturer Part Number"), e["name"])
            found[mpn] = (state.get(e["name"]) or {}).get("found") or {}
            if WANTED.search(" || ".join((e.get("librarian") or {}).get("tried") or [])):
                wanted.add(mpn)
        src = src / "triage.csv"
    with open(src, encoding="utf-8-sig", newline="") as f:
        rows = list({r["mpn"]: r for r in csv.DictReader(f) if (r.get("mpn") or "").strip()}.values())
    return [(r, found.get(r["mpn"]) or {}) for r in rows if everything or wanted is None or r["mpn"] in wanted]


def source(where):
    """Which kind of link a label names."""
    w = str(where or "")
    return ("another maker" if w.endswith(D.OTHER_MAKER) else "Internet Archive" if w.startswith(AR.WHERE) else
            "maker pattern" if ML.guessed(w) else "LCSC pattern" if "LCSC datasheet URL" in w else
            "distributor's copy" if "a distributor's copy" in w else "KiCad symbol" if w.startswith("KiCad") else
            "BOM" if w == "BOM" else "part search")


SECRET = re.compile(r"((?:[?&;]|&amp;)[\w.-]*(?:token|sig|secret|passw|pwd|key|auth|credential|session|expires|policy|jwt|hdn)"
                    r"[\w.-]*=)[^&;#\s'\")|]+", re.I)


def no_secrets(v):
    """v (a line of the output) with no user:password@ and no key, token or signature of a link's query in its texts:
    the files are for sharing."""
    if isinstance(v, dict):
        return {k: no_secrets(x) for k, x in v.items()}
    if isinstance(v, list):
        return [no_secrets(x) for x in v]
    return SECRET.sub(r"\1...", re.sub(r"//[^/@\s]*@", "//", v)) if isinstance(v, str) else v


def failed(errors):
    """Why no link gave a PDF: a refusal beats a wrong document beats a dead link (what a person could do next)."""
    text = " | ".join(errors)
    if re.search(r"HTTP (?:401|403|429|5\d\d)|timed? ?out|Timeout|Connection|refused|bot|captcha|too slow|SSL", text, re.I):
        return "blocked"
    return "wrong" if re.search(r"opens as |doesn't mention |a guessed link", text) else "dead"


def check(rd, row, found):
    mpn, maker = row["mpn"].strip(), row.get("manufacturer") or row.get("src_manufacturer") or ""
    ln = {"mpn": mpn, "manufacturer": row.get("manufacturer"), "lcsc": (row.get("lcsc") or "").split(" ")[0]}
    links = D.datasheet_urls(None, ln, row, found)
    out, t0 = {"mpn": mpn, "maker": maker, "links": len(links)}, time.time()
    if not links:
        return dict(out, outcome="no_link", seconds=0)
    try:
        job = rd.job(mpn, links, row.get("src_package") or row.get("package"), mpn=mpn, maker=maker or None)
        prov, data = job["prov"], job.get("data")
        errors = [f"{a['where']}: {a['error']}" for a in prov.get("attempts") or []]
    except D.DatasheetError as e:
        prov, data, errors = {}, None, [str(e)]
    out.update(seconds=round(time.time() - t0, 1), tried=errors,
               wrong_docs=sum(bool(re.search(r"opens as |doesn't mention |a guessed link", e)) for e in errors))
    if data is None:
        return dict(out, outcome=failed(errors))
    where, texts = prov.get("where"), DR.page_texts(data) or []
    said = D.mentions_part(texts[:D.MENTION_PAGES], mpn)
    if said is False and len(texts) > D.MENTION_BIG:
        said = D.mentions_part(texts[:D.MENTION_DEEP], mpn)
    docs = [d["code"] for d in prov.get("outline") or []]
    urls = [u for u, _ in links]
    of = (prov.get("archived") or {}).get("of") or prov["url"]
    return dict(out, outcome="archive" if prov.get("archived") else "other_maker" if prov.get("other_maker") else
                "unnamed" if prov.get("unnamed") else "pdf", source=source(where), url=prov["url"],
                rank=next((i + 1 for i, u in enumerate(urls) if of in (u, D.api_url(u))), None), way=prov.get("via") or "plain",
                names={True: "yes", False: "no"}.get(said, "can't tell"), pages=prov.get("pages"),
                site=re.sub(r"^https?://([^/]*).*", r"\1", prov.get("final_url") or prov["url"]),
                sibling=D.sibling_sheet(texts[:40], mpn) or "", drawing_docs=docs,
                drawing_docs_missing=[r[0] for r in OD.refs(texts, mpn, row.get("src_package")) if r[0] not in docs])


def summary(rows):
    got = [r for r in rows if r.get("url")]
    return {"parts": len(rows), "outcome": dict(Counter(r["outcome"] for r in rows).most_common()),
            "source of the PDF": dict(Counter(r["source"] for r in got).most_common()),
            "way it was downloaded": dict(Counter(r["way"] for r in got).most_common()),
            "names the part": dict(Counter(r["names"] for r in got).most_common()),
            "headed by a sibling part": [r["mpn"] for r in got if r["sibling"]],
            "parts that met a wrong document on the way": sum(bool(r.get("wrong_docs")) for r in rows),
            "drawing in a separate document": {"got": [r["mpn"] for r in got if r["drawing_docs"]],
                                               "missing": [r["mpn"] for r in got if r["drawing_docs_missing"]]}}


def main(argv=None, http=None, sleep=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="a triage .csv, or a finished librarian run's output folder")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--all", action="store_true", help="every part, not only those the finished run wanted a datasheet for")
    ap.add_argument("--only", action="append", metavar="MPN")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--resume", action="store_true", help="go on with an OUT folder that was stopped")
    a = ap.parse_args(argv)
    out = Path(a.out)
    log = out / "parts.jsonl"
    if out.exists() and any(out.iterdir()) and not a.resume:
        ap.error(f"{out} is not empty: a cold start needs a new folder (--resume goes on with this one)")
    todo = [p for p in parts(a.source, a.all) if not a.only or p[0]["mpn"] in a.only][:a.limit]
    out.mkdir(parents=True, exist_ok=True)
    done = {r["mpn"]: r for r in map(json.loads, log.read_text(encoding="utf-8").splitlines())} if log.exists() else {}
    if http is None:
        from ecadlib.httpcache import CachedHTTP
        http = CachedHTTP(out / "cache", min_interval=1.0, timeout=60)
    rd = D.Reader(out, out / "cache", rules=RULES, http=http, estimate=True, handoff=False, log=None, sleep=sleep)
    rd.key = None                                      # nothing here can ask a model, whatever key the machine has
    for i, (row, found) in enumerate(todo, 1):
        if row["mpn"] in done:
            continue
        try:
            r = check(rd, row, found)
        except Exception as e:                         # one odd PDF does not end the run; it is counted
            r = {"mpn": row["mpn"], "maker": row.get("manufacturer"), "outcome": "error", "tried": [f"{type(e).__name__}: {e}"]}
        r = done[r["mpn"]] = no_secrets(r)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"[{i}/{len(todo)}] {r['mpn']}: {r['outcome']} {r.get('source') or ''} {r.get('site') or ''}", flush=True)
    rows = [done[r["mpn"]] for r, _ in todo]
    with open(out / "parts.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows({k: " | ".join(map(str, v)) if isinstance(v, list) else v for k, v in r.items()} for r in rows)
    s = summary(rows)
    (out / "summary.json").write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(s, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
