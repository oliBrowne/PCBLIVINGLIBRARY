"""Sonnet 5.6 (released 2026-12-21) has a price, so a dollar cap holds on it instead of refusing every send."""
import tempfile
from unittest import mock

from ecadlib import datasheet as D
from ecadlib import ds_route as DR

M = "claude-sonnet-5-6"


def _jobs(n):
    return [{"name": f"P{i}", "url": "https://example.com/x.pdf", "body": {"model": M, "messages": [], "max_tokens": 16000},
             "prov": {"pages": 40}} for i in range(n)]


def test_sonnet_5_6_is_priced_like_sonnet_5_5():
    assert D.price_of(M) == (2.0, 10.0) == D.price_of("claude-sonnet-5-5")
    assert D.price_of(M + "-20261221") == (2.0, 10.0)          # a dated id at its alias's price
    assert DR.CACHE_READ[M] == 0.10                              # 5% of input (pricing page)


def test_cap_stops_a_sonnet_5_6_run():
    with tempfile.TemporaryDirectory() as d:
        rd = D.Reader(d, d, key=None, http=None, log=None, rules={"datasheet": {"max_cost_usd": 0.5, "model": M}})
        rd.cap_set = True
        with mock.patch.object(D.requests, "post", side_effect=AssertionError("nothing may be sent")):
            est = rd.estimate(_jobs(1))
            assert est["usd_max"] and est["usd_max"] > 0, est   # priced, not "no price known"
            rd._guard_cost(_jobs(1))                           # one part fits under $0.50
            try:
                rd._guard_cost(_jobs(20))                      # twenty more do not: refused before sending
                raise AssertionError("the cap did not stop a Sonnet 5.6 run")
            except D.DatasheetError as e:
                assert "no price known" not in str(e), e
