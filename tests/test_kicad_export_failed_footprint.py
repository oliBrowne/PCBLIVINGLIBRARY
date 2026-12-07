"""A part whose KiCad footprint step fails is not published at all: no symbol with an empty Footprint field, no
publish line in the ledger, nothing for kicad-pcm to package. A version exported before stays as it was."""
import tempfile
from pathlib import Path

from ecadlib import kicad_export as X, kicad_import as K, ledger as LG
from tests import test_kicad_export as TX
from tests.fixtures_lite import lite

Q = lambda *a, **k: None
PART = "RES-0603-10k"


def _export(d, monkeypatch, fail):
    plan, items, http = TX._plan(d)
    orig, orig_fetch = X.altium_model, K.fetch

    def boom(pcblib, fpn, *a, **k):
        if fail and fpn.startswith("R_0603"):
            raise ValueError("SIMULATED: the 3D model is too large")
        return orig(pcblib, fpn, *a, **k)
    monkeypatch.setattr(X, "altium_model", boom)      # no KiCad STEP to be had: the .PcbLib's model step runs
    monkeypatch.setattr(K, "fetch", lambda h, repo, path: None if repo == "kicad-packages3D" else orig_fetch(h, repo, path))
    out = Path(d) / "kx"
    return plan, out, X.export(plan, out, "ecadlib", http=http, log=Q)


def _publishes(plan):
    return [e for e in LG.Ledger(plan.parent).history(PART) if e.get("event") == "publish"]


@lite
def test_failed_footprint_step_publishes_nothing_of_the_part(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        plan, out, rep = _export(d, monkeypatch, fail=True)
        assert any("SIMULATED" in e and PART in e for e in rep["errors"]), rep["errors"]
        assert PART not in TX._syms(out / "ecadlib.kicad_sym")              # no symbol without its footprint
        assert not [r for r in rep["parts"] if r["part"] == PART]
        assert not list((out / "ecadlib.pretty").glob("R_0603*"))
        assert _publishes(plan) == []                                       # the ledger records no publish
        skipped = [s for s in rep["skipped"] if s["part"] == PART]          # and the part is reported, with the reason
        assert skipped and "SIMULATED" in skipped[0]["why"], rep["skipped"]
        assert not any("SIMULATED" in str(v) for v in rep["models"].values())


@lite
def test_failed_footprint_step_keeps_the_version_exported_before(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        plan, out, rep = _export(d, monkeypatch, fail=False)
        assert rep["errors"] == [] and len(_publishes(plan)) == 1
        sym = (out / "ecadlib.kicad_sym").read_bytes()
        fp = next((out / "ecadlib.pretty").glob("R_0603*")).read_bytes()
        plan, out, rep = _export(d, monkeypatch, fail=True)
        assert any("SIMULATED" in e for e in rep["errors"])
        assert (out / "ecadlib.kicad_sym").read_bytes() == sym              # the good version stays, whole
        assert next((out / "ecadlib.pretty").glob("R_0603*")).read_bytes() == fp
        assert [k["part"] for k in rep["kept"]] == [PART]
        assert len(_publishes(plan)) == 1                                   # nothing new was published
