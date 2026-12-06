"""KiCad library content (CC-BY-SA 4.0) that stays in an export while its part is held keeps its credit: the report
still says the library holds KiCad content, the NOTICE.txt stays, and kicad-pcm labels the package CC-BY-SA."""
import json, tempfile
from pathlib import Path

from ecadlib import kicad_export as X, kicad_pcm as KP
from tests import test_kicad_export as TX

Q = lambda *a, **k: None


def test_kept_kicad_parts_keep_the_cc_by_sa_label():
    with tempfile.TemporaryDirectory() as d:
        plan, items, http = TX._plan(d)
        out = Path(d) / "kx"
        rep = X.export(plan, out, "ecadlib", http=http, log=Q)
        assert rep["kicad_content"] and not rep["errors"]
        kic = [n for n, i in items.items() if any(str((i.get("source") or {}).get(k) or "").startswith("kicad:")
                                                  for k in ("symbol", "footprint"))]
        assert kic
        pl = json.loads(plan.read_text(encoding="utf-8"))
        for it in pl:                          # every KiCad-sourced part is held now; what was exported stays
            if it["name"] in kic:
                it["status"], it["hold_reasons"] = "held", ["height: test hold"]
        plan.write_text(json.dumps(pl, indent=1), encoding="utf-8")
        for _ in range(2):                     # and it stays labelled on every later export, not only the next one
            rep = X.export(plan, out, "ecadlib", http=http, log=Q)
            assert sorted(k["part"] for k in rep["kept"]) == sorted(kic), rep["kept"]
            assert rep["kicad_content"] is True
            assert rep["libraries"]["ecadlib"]["kicad_content"] is True
        assert "CC-BY-SA" in (out / "NOTICE.txt").read_text(encoding="utf-8")
        KP.build(out, Path(d) / "pcm", name="ecadlib", log=Q, schema=False)
        assert json.loads((Path(d) / "pcm" / "metadata.json").read_text(encoding="utf-8"))["license"] == KP.KICAD_LICENSE
