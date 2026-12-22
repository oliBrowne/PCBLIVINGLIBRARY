"""Fill the set-aside truth (ecadlib/eval/extraction/aside.json) from KiCad's own libraries.

    python scripts/extraction_aside.py --symbols <kicad-symbols checkout> --footprints <kicad-footprints checkout>

Which KiCad symbol / footprint is the exact part was decided by hand and stands in aside.json ("symbol", "footprint",
"skip"); this fills in each entry's pin numbers and names and the footprint's pad positions, the numbers the score needs.
No KiCad file is copied. A part is only listed when KiCad has that very part in that very package; "skip": ["pins"] where
the pipeline used KiCad's symbol and so asked the read for none. Never add or drop a part because of how its read scored."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ecadlib import footprint_bench, kicad_import as K                           # noqa: E402
from ecadlib.eval.build_set import pins_of                                       # noqa: E402

FILE = Path(__file__).resolve().parent.parent / "ecadlib" / "eval" / "extraction" / "aside.json"


def head(d):
    r = subprocess.run(["git", "-C", str(d), "log", "-1", "--format=%H %cs"], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


def fill(entry, symbols, footprints):
    out = {k: entry[k] for k in ("symbol", "footprint", "skip", "why") if entry.get(k)}
    if entry.get("symbol"):
        lib, name = entry["symbol"].split(":")
        got = K.load_symbol(f"{Path(symbols) / (lib + '.kicad_symdir') / (name + '.kicad_sym')}:{name}", None)
        chain = got[0] if isinstance(got, tuple) else got
        for node in chain:
            K.expand_stacked(node)
        if "pins" not in (entry.get("skip") or []):
            out["pins"] = [list(p) for p in pins_of(chain)]
    if entry.get("footprint"):
        lib, name = entry["footprint"].split(":")
        t = (Path(footprints) / f"{lib}.pretty" / f"{name}.kicad_mod").read_text(encoding="utf-8")
        pads = footprint_bench.numbers(t)["pads"]
        out["numbers"] = {"pads": [[p[0]] + [round(float(v), 4) for v in p[1:]] for p in pads]}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--footprints", required=True)
    a = ap.parse_args(argv)
    j = json.loads(FILE.read_text(encoding="utf-8"))
    j["kicad"] = {"symbols": head(a.symbols), "footprints": head(a.footprints)}
    parts = {m: fill(e, a.symbols, a.footprints) for m, e in sorted(j["parts"].items())}
    FILE.write_text(json.dumps({k: v for k, v in j.items() if k != "parts"}, ensure_ascii=False)[:-1] + ', "parts": {\n'
                    + ",\n".join(f"  {json.dumps(m)}: {json.dumps(e, ensure_ascii=False)}" for m, e in parts.items()) + "\n}}\n",
                    encoding="utf-8")
    print(f"{len(parts)} parts: {sum(bool(e.get('pins')) for e in parts.values())} with pins, "
          f"{sum(bool(e.get('numbers')) for e in parts.values())} with a footprint")


if __name__ == "__main__":
    main()
