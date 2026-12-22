"""2026-12-22: Nexar's API terms allow an answer to be stored for 24 hours; the HTTP cache kept it a week, and served it
for ever with --offline.
Run:
    python -m tests.test_nexar_cache_24h_1222"""
import os, time

from tests.fixtures_lite import lite

from ecadlib.httpcache import CachedHTTP

NEXAR, MOUSER = "https://api.nexar.com/graphql", "https://api.mouser.com/api/v1/search/partnumber"


class _Answer:
    status_code, text, ok, headers = 200, '{"data": {"supSearchMpn": {"hits": 1}}}', True, {}


def _client(d, sent, offline=False):
    h = CachedHTTP(d, min_interval=0, offline=offline)
    h.s.request = lambda method, url, **kw: sent.append(url) or _Answer()
    return h


def _age(d, hours):
    for f in d.glob("*.json"):
        os.utime(f, (time.time() - hours * 3600,) * 2)


@lite
def test_nexar_answer_is_used_for_a_day_and_then_deleted(tmp_path):
    sent = []
    for url in (NEXAR, MOUSER):
        _client(tmp_path, sent).post(url, "{}")
    _age(tmp_path, 23)
    assert _client(tmp_path, sent).post(NEXAR, "{}").from_cache and sent == [NEXAR, MOUSER], sent
    _age(tmp_path, 25)
    off = _client(tmp_path, sent, offline=True)                         # opening the cache deletes it
    assert len(list(tmp_path.glob("*.keep.json"))) == 0, list(tmp_path.iterdir())
    assert off.post(NEXAR, "{}").error and off.post(MOUSER, "{}").from_cache     # the others: as before
    assert not _client(tmp_path, sent).post(NEXAR, "{}").from_cache and sent[-1] == NEXAR, sent


@lite
def test_a_long_running_client_and_an_older_ecadlibs_entry(tmp_path):
    sent = []
    h = _client(tmp_path, sent)
    h.post(NEXAR, "{}")
    new = next(tmp_path.glob("*.keep.json"))
    old = tmp_path / new.name.replace(".keep.json", ".json")            # the name it had before 2026-12-22
    old.write_bytes(new.read_bytes())
    new.unlink()
    assert h.post(NEXAR, "{}").from_cache and new.exists() and not old.exists(), "a young one is used, under the new name"
    old.write_bytes(new.read_bytes())
    _age(tmp_path, 25)
    assert not h.post(NEXAR, "{}").from_cache and len(sent) == 2, sent
    assert not old.exists() and new.exists()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
