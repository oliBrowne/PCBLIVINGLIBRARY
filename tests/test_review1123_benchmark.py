"""Full review 2026-11-23, groups 4 and 5.2: the benchmark's honesty and the money it records.
4.1 a part built from the read's own land was "unverified", outside "built wrong", and the gate stayed green.
4.2 a part with a fifth of its pin names wrong was scored right.
4.3 a dated or Bedrock model name missed the long-prompt and cache-read prices; --repeat N with no cap given spent
    N times the default cap.
5.2 Nexar was still asked for prices and stock; kicad-pcm still packaged a SPICE model folder."""
import json, os
from unittest import mock

from ecadlib import ai_cost as AC, datasheet as D, ds_route as DR, kicad_pcm as KP, part_lookup as PL, rules as RU
from ecadlib.eval import gate as G, runner as R, score as S
from tests.fixtures_lite import lite


# ---------------------------------------------------------------- 4.1 unverified parts and the gate
def _rep(unverified=(), wrong=(), holds=()):
    ids = [*unverified, *wrong]
    cases = [{"id": i, "pass": False, "source": "datasheet", "family": "soic", "defect_holds": list(holds),
              "errors": ["pads: 14 pads out of tolerance: pad 1: pos off 0.250, size off 0.500"]} for i in ids]
    return {"meta": {"set": "kicad-v1", "wall_s": 1.0, "network_requests": 0},
            "summary": {"families": {}, "overall": {"cases": len(ids), "pass": 0},
                        "outcome": {"built_wrong": sorted(wrong), "unverified": sorted(unverified)}},
            "cases": cases}


BASE = {"families": {}, "passing": [], "overall": {"cases": 0, "pass": 0}}


def test_the_gate_is_not_green_with_an_unverified_part():
    res = G.check(_rep(unverified=["soic-A", "soic-B"]), BASE, subset=True)
    assert not res["ok"], res["text"]
    assert res["unverified"] == ["soic-A", "soic-B"] and res["built_wrong"] == [], res
    assert sum("built and unverified" in p for p in res["problems"]) == 2, res["problems"]
    assert "built wrong 0, unverified 2" in res["text"], res["text"]
    assert "nothing built wrong" not in res["text"], res["text"]


def test_unverified_is_never_counted_as_built_wrong():
    res = G.check(_rep(unverified=["soic-A"], wrong=["soic-W"]), BASE, subset=True)
    assert res["built_wrong"] == ["soic-W"] and res["unverified"] == ["soic-A"], res
    assert "built wrong 1, unverified 1" in res["text"], res["text"]
    assert any(p.startswith("soic-W: built wrong") for p in res["problems"]), res["problems"]
    assert any(p.startswith("soic-A: built and unverified") for p in res["problems"]), res["problems"]


def test_allow_unverified_passes_and_still_lists_them():
    res = G.check(_rep(unverified=["soic-A"]), BASE, subset=True, allow_unverified=True)
    assert res["ok"] and res["unverified"] == ["soic-A"] and res["unverified_allowed"], res
    assert "UNVERIFIED (1" in res["text"] and "soic-A: built and unverified" in res["text"], res["text"]
    assert "1 unverified part allowed" in res["text"], res["text"]
    # a built-wrong part still fails with the flag on
    assert not G.check(_rep(unverified=["soic-A"], wrong=["soic-W"]), BASE, subset=True, allow_unverified=True)["ok"]


def test_the_gate_says_whether_the_release_check_held_the_unverified_part():
    free = G.check(_rep(unverified=["soic-A"]), BASE, subset=True)["problems"][0]
    held = G.check(_rep(unverified=["soic-A"], holds=["footprint: pad 3 overlaps pad 4"]), BASE, subset=True)["problems"][0]
    assert "found no defect" in free and "holds it: footprint: pad 3 overlaps pad 4" in held, (free, held)


def test_a_clean_run_is_still_green_and_says_nothing_is_unverified():
    res = G.check(_rep(), BASE, subset=True)
    assert res["ok"] and res["unverified"] == [] and not res["unverified_allowed"], res
    assert "nothing built wrong, nothing unverified" in res["text"], res["text"]


def test_one_line_results_give_both_numbers():
    assert R.outcome_words({"built_wrong": [], "unverified": ["a", "b"]}) == "built wrong 0, unverified 2"
    assert R.outcome_words({}) == "built wrong 0, unverified 0"


def test_gate_command_has_the_allow_flag():
    import contextlib, io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            G.main(["--help"])
        except SystemExit:
            pass
    assert "--allow-unverified" in out.getvalue()


# ---------------------------------------------------------------- 4.2 pin names
TEN = [("1", "VDD"), ("2", "GND"), ("3", "SDA"), ("4", "SCL"), ("5", "A0"), ("6", "A1"), ("7", "INT"), ("8", "EN"),
       ("9", "RESET"), ("10", "WP")]


def _names(mine, ref=TEN):
    return S.score_symbol(mine, ref)["symbol_names"]


def test_spellings_of_the_same_name_still_agree():
    ref = [("1", "VI"), ("2", "GND"), ("3", "EN"), ("4", "~{RESET}"), ("5", "VO"), ("6", "NC"), ("7", "TA0.2/P1.3"),
           ("8", "AVDD_1V8"), ("9", "GND/HS"), ("10", "SwC")]
    mine = [("1", "VIN"), ("2", "VSS"), ("3", "Enable"), ("4", "RESET#"), ("5", "VOUT"), ("6", "N.C."), ("7", "P1.3/TA0.2"),
            ("8", "AVDD (1.8V)"), ("9", "GND"), ("10", "Switch Collector")]
    f = _names(mine, ref)
    assert f["ok"] and f["matched"] == 10, f
    assert _names([(n, s.lower()) for n, s in TEN])["ok"]                # case is not a different name


def _other_names(model):
    return [f"{model}-20260115", f"us.anthropic.{model}", f"anthropic.{model}-20260115-v1:0",
            f"arn:aws:bedrock:us-east-1:123456789012:inference-profile/eu.anthropic.{model}-20260115-v1:0"]


def test_a_dated_or_bedrock_name_pays_the_long_prompt_price():
    assert DR.LONG_PROMPT, "the table this test walks is empty"
    for model, (limit, tier) in DR.LONG_PROMPT.items():
        use = {"input_tokens": limit + 50_000, "output_tokens": 2000}
        want = DR.usage_usd(model, use)
        assert DR.prices(model, limit + 1) == tier and DR.prices(model, limit) == D.price_of(model)
        for name in _other_names(model):
            assert DR.prices(name, limit + 1) == tier, name
            assert DR.prices(name, limit) == D.price_of(model), name
            assert DR.usage_usd(name, use) == want, (name, DR.usage_usd(name, use), want)
            assert D.worst_usd(name, limit + 1, 1000) == D.worst_usd(model, limit + 1, 1000), name


def test_a_dated_or_bedrock_name_pays_the_models_own_cache_read_price():
    assert DR.CACHE_READ, "the table this test walks is empty"
    use = {"cache_read_input_tokens": 1_000_000, "output_tokens": 1}
    for model in DR.CACHE_READ:
        want = DR.usage_usd(model, use)
        for name in _other_names(model):
            assert DR.usage_usd(name, use) == want, (name, DR.usage_usd(name, use), want)


def test_every_priced_claude_model_costs_the_same_under_its_other_names():
    use = {"input_tokens": 150_000, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 50_000,
           "output_tokens": 3000}
    for model in D.PRICES:
        for name in _other_names(model):
            assert DR.usage_usd(name, use) == DR.usage_usd(model, use), name


def test_a_model_with_no_known_price_has_no_cost_never_zero():
    use = {"input_tokens": 150_000, "output_tokens": 2000}
    for name in ("claude-not-a-model-9", "claude-not-a-model-9-20260115", "us.anthropic.claude-not-a-model-9"):
        assert DR.prices(name, 150_000) is None and DR.usage_usd(name, use) is None, name
        assert D.worst_usd(name, 150_000, 1000) is None, name


# ---------------------------------------------------------------- --repeat and the default cap
@lite
def test_repeat_with_no_cap_given_shares_the_default_cap(tmp_path):
    """Nothing is sent: each run's spend is a $4 line written to its own cost ledger when its reader is made."""
    made = []

    class Spy(R.EvalReader):
        def __init__(self, lib, *a, **k):
            super().__init__(lib, *a, **k)
            made.append(self._cap())
            p = AC.ledger(lib)
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps({"usd": 4.0, "model": "x"}) + "\n")

    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith("ECADLIB_")}
    env["ECADLIB_NO_STORED_KEYS"] = "1"
    logs = []
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(R, "EvalReader", Spy):
        R.run("kicad-v1", tmp_path / "run", limit=2, sources=["standard", "datasheet"], offline=True,
              cache=tmp_path / "cache", http=G.NoNetwork(), rules=RU.load({}), log=lambda *a: logs.append(" ".join(map(str, a))),
              repeat=4)
    cap = D.DEFAULT_MAX_COST_USD
    assert made == [cap, cap - 4.0, cap - 8.0], made                    # $10, $6, $2: then the cap is used up
    assert sum(made[1:]) < cap * 2 and any("repeat 4: not run" in x for x in logs), (made, logs)


# ---------------------------------------------------------------- 5.2 cut features
def test_nexar_is_not_asked_for_prices_or_stock():
    for q in (PL.NexarSourcing.Q_PART, PL.NexarSourcing.Q_PART_ALT, PL.NexarSourcing.Q_SEARCH):
        for word in ("inventoryLevel", "prices", "convertedPrice", "moq", "orderMultiple", "clickUrl", "packaging"):
            assert word not in q, (word, q)
        assert "offers { sku }" in q                                     # the LCSC number is an LCSC offer's SKU


def test_the_lcsc_number_still_comes_from_a_nexar_offer_with_only_a_sku():
    part = {"mpn": "CH340C", "manufacturer": {"name": "WCH"},
            "sellers": [{"company": {"name": "LCSC"}, "isAuthorized": False, "offers": [{"sku": "C84681"}]}]}
    info = PL.nexar_info(part, "nexar", "USD")
    assert [(o.distributor, o.sku, o.stock, o.breaks) for o in info.offers] == [("LCSC", "C84681", None, [])], info.offers


@lite
def test_kicad_pcm_does_not_package_a_spice_model_folder(tmp_path):
    exp = tmp_path / "kx"
    (exp / "m.sim").mkdir(parents=True)
    (exp / "m.sim" / "AO3401A.lib").write_text(".model AO3401A PMOS (VTO=-0.9)\n", encoding="utf-8")
    (exp / "m.pretty").mkdir()
    (exp / "m.pretty" / "R_0603.kicad_mod").write_text('(footprint "R_0603" (layer "F.Cu"))\n', encoding="utf-8")
    files = KP.stage(exp, "m", "local.ecadlib.m", "PCM_", 8)
    assert "footprints/m.pretty/R_0603.kicad_mod" in files, sorted(files)
    assert not [k for k in files if ".sim" in k], sorted(files)
