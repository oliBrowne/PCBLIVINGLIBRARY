"""Held changes that share a file are approved together, so each one's card, digest and questions are those of both."""
import contextlib
import io

from ecadlib import change_cli as CC, change_gate as CG, ledger as LG, librarian as L, resolve as R
from tests.fixtures_lite import lite
from tests.test_audit1222_approved_look import ANN, BOB, HEAD


@lite
def test_parts_decided_together_show_the_questions_of_both(tmp_path):
    """Two resistors on one Resistor.SchLib, a contradicted land picked for each: approving one releases both, so its
    card, `part show` and its digest are of both (review 2026-12-22: the other one's question was answered unseen, and
    the card of the part picked first kept a digest that no approval took any more)."""
    lib, names, land = tmp_path / "lib", ("RES-0603-10k", "RES-0603-22k"), "spec:R_0805_2012Metric"
    lib.mkdir()
    (lib / "ecadlib.toml").write_text("[change]\napprovers = 1\n", encoding="utf-8")
    (tmp_path / "bom.csv").write_text(HEAD + "R1,1,10k,R_0603_1608Metric,Acme,ACR-10K1,RES 10k 1% 0603\n"
                                             "R2,1,22k,R_0603_1608Metric,Acme,ACR-22K1,RES 22k 1% 0603\n", encoding="utf-8")
    L.run(tmp_path / "bom.csv", out=lib, sources=["standard"], offline=True, cache=tmp_path / "cache", allow=names, user=ANN,
          reason="package compared with the datasheet", log=lambda *a, **k: None)
    plan = lib / "plan.json"
    for n in names:
        R.choose(plan, n, "footprint", land, user=ANN, src=R.Sources(tmp_path / "cache", (), True))
    cards = {i["name"]: i["change"] for i in CC._load(plan)[1]}
    for n, other in (names, names[::-1]):
        assert cards[n]["with"] == [other] and cards[n]["digest"] == CG.review_digest(LG.Ledger(lib), n), cards[n]
        assert n[-3:] in cards[n]["asked"][0] and cards[n]["asked"][1].startswith(f"{other}: footprint: "), cards[n]["asked"]
        with contextlib.redirect_stdout(io.StringIO()) as said:
            CC.main(["show", str(plan), n])
        assert all(m in said.getvalue() for m in cards[n]["asked"]), said.getvalue()
    rows = CC.approve(plan, [names[0]], who=BOB, comment="both are 0805", digests={names[0]: cards[names[0]]["digest"]})
    assert sorted((r["part"], r["result"]) for r in rows) == [(n, "released") for n in names], rows
