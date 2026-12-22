"""2026-12-22: Nexar's API terms allow an answer to be stored for 24 hours; the HTTP cache kept it a week, and served it
for ever with --offline.
Run:
    python -m tests.test_nexar_cache_24h_1222"""
import json, os, time
from concurrent.futures import ThreadPoolExecutor

from tests.fixtures_lite import lite

from ecadlib.httpcache import CachedHTTP

NEXAR, MOUSER = "https://api.nexar.com/graphql", "https://api.mouser.com/api/v1/search/partnumber"


class _Answer:
    status_code, text, ok, headers = 200, '{"data": {"supSearchMpn": {"hits": 1}}}', True, {}


def _client(d, sent, offline=False):
    h = CachedHTTP(d, min_interval=0, offline=offline)
    h.s.request = lambda method, url, **kw: sent.append(url) or _Answer()
    return h


def _entries(d, url=NEXAR):
    return [f for f in d.glob("*.json") if json.loads(f.read_text(encoding="utf-8"))["url"] == url]


def _age(d, hours):
    """Every stored answer made that old: its fetch time and its file's."""
    then = time.time() - hours * 3600
    for f in d.glob("*.json"):
        e = json.loads(f.read_text(encoding="utf-8"))
        if "fetched" in e:
            f.write_text(json.dumps({**e, "fetched": then}), encoding="utf-8")
        os.utime(f, (then, then))


@lite
def test_nexar_answer_is_used_for_a_day_and_then_deleted(tmp_path):
    sent = []
    for url in (NEXAR, MOUSER):
        _client(tmp_path, sent).post(url, "{}")
    _age(tmp_path, 23)
    assert _client(tmp_path, sent).post(NEXAR, "{}").from_cache and sent == [NEXAR, MOUSER], sent
    _age(tmp_path, 25)
    off = _client(tmp_path, sent, offline=True)                         # opening the cache deletes it
    assert not _entries(tmp_path) and len(_entries(tmp_path, MOUSER)) == 1, list(tmp_path.iterdir())
    assert off.post(NEXAR, "{}").error and off.post(MOUSER, "{}").from_cache     # the others: as before
    assert not _client(tmp_path, sent).post(NEXAR, "{}").from_cache and sent[-1] == NEXAR, sent


@lite
def test_a_client_open_for_longer_than_a_day(tmp_path):
    for offline in (False, True):
        sent = []
        _client(tmp_path, sent).post(NEXAR, "{}")
        h = _client(tmp_path, sent, offline)
        _age(tmp_path, 25)
        assert not h.post(NEXAR, "{}").from_cache and len(_entries(tmp_path)) == (0 if offline else 1), sent


@lite
def test_an_older_ecadlibs_nexar_answers_are_deleted_and_no_other(tmp_path):
    """They hold no fetch time, and the file's date is the copy's in a copied cache: their age is not known."""
    for i, url in enumerate((NEXAR, NEXAR, MOUSER, "https://api.nexar.com.evil.example/graphql")):
        f = tmp_path / f"{i:032x}.json"
        f.write_text(json.dumps({"url": url, "status": 200, "text": NEXAR}), encoding="utf-8")
        os.utime(f, (time.time() - 30 * 86400 * (i != 1),) * 2)
    (tmp_path / "kicad_library_index.json").write_text("{}", encoding="utf-8")
    (tmp_path / "damaged.json").write_bytes(b"\xff\xfe")
    (tmp_path / "folder.json").mkdir()
    _client(tmp_path, [], offline=True)
    assert sorted(f.name for f in tmp_path.glob("*.json")) == [f"{2:032x}.json", f"{3:032x}.json", "damaged.json", "folder.json",
                                                              "kicad_library_index.json"]


@lite
def test_the_age_is_the_fetch_time_not_the_files_date(tmp_path):
    sent = []
    _client(tmp_path, sent).post(NEXAR, "{}")
    f = _entries(tmp_path)[0]
    e = json.loads(f.read_text(encoding="utf-8"))
    for hours, used in ((25, False), (-20 * 24, False), (23, True)):    # copied late; a clock set back; still young
        f.write_text(json.dumps({**e, "fetched": time.time() - hours * 3600}), encoding="utf-8")     # the file: just now
        assert _client(tmp_path, sent, offline=True).post(NEXAR, "{}").from_cache is used and f.exists() is used, hours
    os.utime(f, (time.time() + 20 * 86400,) * 2)
    assert _client(tmp_path, sent, offline=True).post(NEXAR, "{}").from_cache


@lite
def test_many_clients_on_one_old_entry(tmp_path):
    sent = []
    a = [_client(tmp_path, sent) for _ in range(8)]
    a[0].post(NEXAR, "{}")
    f = _entries(tmp_path)[0]
    e = json.loads(f.read_text(encoding="utf-8"))
    e.pop("fetched")
    for _ in range(20):
        f.write_text(json.dumps(e), encoding="utf-8")
        with ThreadPoolExecutor(8) as ex:
            assert all(r.status == 200 for r in ex.map(lambda h: h.post(NEXAR, "{}"), a))


@lite
def test_another_hosts_entry_is_opened_once_per_process(tmp_path):
    import builtins
    from ecadlib import httpcache as HC
    for i in range(50):
        (tmp_path / f"{i:032x}.json").write_text(json.dumps({"url": MOUSER, "status": 200, "text": "{}"}), encoding="utf-8")
    opened = []
    HC.open = lambda *a, **k: opened.append(a[0]) or builtins.open(*a, **k)
    try:
        _client(tmp_path, [])
        _client(tmp_path, [])
    finally:
        del HC.open
    assert len(opened) == 50, len(opened)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


@lite
def test_an_entry_another_client_has_open_does_not_lose_the_answer(tmp_path, monkeypatch):
    """Windows refuses to replace a file somebody reads (CI, 2026-12-22: WinError 5)."""
    from ecadlib import fsutil as FS
    def refused(*a):
        raise PermissionError(5, "Access is denied")
    sent = []
    c = _client(tmp_path, sent)
    monkeypatch.setattr(FS, "replace", refused)
    assert c.post(NEXAR, "{}").status == 200 and len(sent) == 1
    assert not list(tmp_path.rglob("*.tmp"))
