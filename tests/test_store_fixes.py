"""Shared store, review 2026-11-25 (S1, S2, S4-S7): a snapshot is as old as what it holds, a copy dated in the future
is never new, what makes a record "confirmed", and what a run does with a record its own free sources can make."""
import copy, datetime, io, json, zipfile
from pathlib import Path

from ecadlib import store_client as SC, store_keys as SK
from tests.fixtures_lite import lite
from tests.test_store_client import BASE, FakeHTTP, make_store

NOW = 1_800_000_000.0                                   # a fixed "now" for every clock here
SNAP = SC.default_snapshot_url(BASE)
PART = ("TI", "NE555DR")


def copy_of(x):
    return copy.deepcopy(x)


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def snap_zip(root, made=None, raw=None):
    """The store folder as a snapshot zip; made: seconds (written as snapshot.json), raw: snapshot.json's own text."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(Path(root).rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(root).as_posix())
        if raw is not None or made is not None:
            z.writestr("snapshot.json", raw if raw is not None else json.dumps({"made": iso(made)}))
    return buf.getvalue()


def snap_store(tmp_path, name, data, now=NOW, **kw):
    return SC.Store(BASE, http=FakeHTTP(None, zips={SNAP: data}), cache_dir=Path(tmp_path) / name, mode="snapshot",
                    now=lambda: now, **kw)


def built_from(root):
    """A plan item built from the store's record of PART."""
    h = SC.Store(str(root)).lookup(*PART)
    return {"name": "U1", "source": {"symbol": h.source, "footprint": h.source}, "store": {"keys": {h.key_id: h.key}}}


# ---------------------------------------------------------------- S2: a snapshot is as old as what it holds
@lite
def test_snapshot_is_dated_by_when_it_was_made_not_by_its_download(tmp_path):
    root = make_store(Path(tmp_path) / "s", [(*PART, {})])
    item = built_from(root)
    st = snap_store(tmp_path, "fresh", snap_zip(root, NOW - 3600))
    assert st.lookup(*PART) and st.trouble == [] and SC.problems(item, st) == []
    # the weekly workflow stopped 90 days ago: the zip is downloaded today, and still holds what was withdrawn since
    st = snap_store(tmp_path, "old", snap_zip(root, NOW - 90 * 86400))
    assert st.lookup(*PART) is None and st.lookup(*PART) is None
    assert len(st.trouble) == 1 and "was made 90 days ago" in st.trouble[0], st.trouble
    probs = SC.problems(item, st)                                 # and a part built from it is held
    assert len(probs) == 1 and probs[0][0].get("unchecked") and "withdrawals could not be checked" in probs[0][1]
    # made 12 days ago: too old to build a new part from, young enough to keep vouching for parts built earlier
    st = snap_store(tmp_path, "mid", snap_zip(root, NOW - 12 * 86400))
    assert st.lookup(*PART) is None and "was made 12 days ago" in st.trouble[0] and SC.problems(item, st) == []
    st = snap_store(tmp_path, "edge", snap_zip(root, NOW - SC.SNAPSHOT_MAX_AGE_S + 60))
    assert st.lookup(*PART) and st.trouble == []


@lite
def test_snapshot_with_no_date_or_a_bad_date_is_too_old(tmp_path):
    root = make_store(Path(tmp_path) / "s", [(*PART, {})])
    item = built_from(root)
    cases = {"none": snap_zip(root), "garbage": snap_zip(root, raw="not json"), "list": snap_zip(root, raw="[]"),
             "nomade": snap_zip(root, raw="{}"), "number": snap_zip(root, raw=json.dumps({"made": NOW})),
             "word": snap_zip(root, raw=json.dumps({"made": "yesterday"})),
             "local": snap_zip(root, raw=json.dumps({"made": "2027-01-15T08:00:00"})),      # no time zone
             "future": snap_zip(root, NOW + 30 * 86400)}
    for name, data in cases.items():
        st = snap_store(tmp_path, name, data)
        assert st.lookup(*PART) is None, name
        assert len(st.trouble) == 1 and "does not say when it was made" in st.trouble[0], (name, st.trouble)
        probs = SC.problems(item, st)
        assert len(probs) == 1 and probs[0][0].get("unchecked"), (name, probs)
    st = snap_store(tmp_path, "skew", snap_zip(root, NOW + 60))    # a clock a minute apart is still "now"
    assert st.lookup(*PART) and st.trouble == []


@lite
def test_snapshot_kept_from_an_earlier_run_ages_by_its_content_too(tmp_path):
    root = make_store(Path(tmp_path) / "s", [(*PART, {})])
    data = snap_zip(root, NOW - 8 * 86400)
    assert snap_store(tmp_path, "c", data).lookup(*PART)
    later = NOW + 2 * 86400                                       # same cache; the release still serves the same zip
    st = snap_store(tmp_path, "c", data, now=later)
    assert st.lookup(*PART) is None and "was made 10 days ago" in st.trouble[0], st.trouble
    st = SC.Store(BASE, http=FakeHTTP(None, fail="raise"), cache_dir=Path(tmp_path) / "c", mode="snapshot",
                  now=lambda: later, offline=True)                # offline: the unpacked copy, dated the same way
    assert st.lookup(*PART) is None and any("was made 10 days ago" in x for x in st.trouble), st.trouble


@lite
def test_store_repo_snapshot_says_when_it_was_made(tmp_path, monkeypatch):
    from ecadlib import store_repo as SR2
    from tests.test_store_record import _offline
    from tests.test_store_repo import TPS, rec_of, run, store
    _offline(monkeypatch)
    root = store(tmp_path, rec_of(by="alice"))
    a, b, c = (Path(tmp_path) / n for n in ("a.zip", "b.zip", "c.zip"))
    made = iso(NOW - 86400)
    assert run("snapshot", root, "-o", a, "--at", made)[0] == 0 and run("snapshot", root, "-o", b, "--at", made)[0] == 0
    assert a.read_bytes() == b.read_bytes()                       # the same store and time: the same bytes
    z = zipfile.ZipFile(a)
    assert json.loads(z.read("snapshot.json")) == {"made": made} and z.namelist() == sorted(z.namelist())
    assert SC.made_at(z.read("snapshot.json").decode()) == NOW - 86400
    st = snap_store(tmp_path, "c1", a.read_bytes())
    assert st.lookup(*TPS) and st.trouble == []
    st = snap_store(tmp_path, "c2", a.read_bytes(), now=NOW + 60 * 86400)
    assert st.lookup(*TPS) is None and "was made 61 days ago" in st.trouble[0]
    assert run("snapshot", root, "-o", c)[0] == 0                 # no --at: now
    t = SC.made_at(zipfile.ZipFile(c).read("snapshot.json").decode())
    import time
    assert abs(time.time() - t) < 120
    assert run("snapshot", root, "-o", c, "--at", "yesterday")[0] == 2
    assert not (root / "snapshot.json").exists()                  # in the zip only, never in the store tree


# ---------------------------------------------------------------- S6: a copy dated in the future is never new
def test_age_of():
    assert SC.age_of(NOW - 50, NOW) == 50 and SC.age_of(NOW + 10, NOW) == 0.0
    for bad in (NOW + SC.CLOCK_SKEW_S + 1, None, "x", True, float("nan")):
        assert SC.age_of(bad, NOW) == SC.NO_DATE, bad


@lite
def test_cache_stamped_in_the_future_is_not_trusted_offline(tmp_path):
    root = make_store(Path(tmp_path) / "s", [(*PART, {})])
    item = built_from(root)
    ahead = NOW + 400 * 86400                                     # the clock was a year ahead when the copy was saved
    assert SC.Store(BASE, http=FakeHTTP(root), cache_dir=Path(tmp_path) / "c", now=lambda: ahead).lookup(*PART)
    for kw in ({"offline": True, "http": FakeHTTP(root, fail="raise")}, {"http": FakeHTTP(root, fail="error")}):
        st = SC.Store(BASE, cache_dir=Path(tmp_path) / "c", now=lambda: NOW, **kw)
        assert st.lookup(*PART) is None, kw
        assert any("dated in the future" in x for x in st.trouble), st.trouble
        probs = SC.problems(item, st)
        assert len(probs) == 1 and probs[0][0].get("unchecked"), probs
    st = SC.Store(BASE, http=FakeHTTP(root), cache_dir=Path(tmp_path) / "c", now=lambda: NOW)
    assert st.lookup(*PART) and st.trouble == []                  # online it is simply asked again


@lite
def test_snapshot_stamp_in_the_future_is_not_trusted_offline(tmp_path):
    root = make_store(Path(tmp_path) / "s", [(*PART, {})])
    ahead = NOW + 400 * 86400
    data = snap_zip(root, ahead - 60)
    assert snap_store(tmp_path, "c", data, now=ahead).lookup(*PART)
    st = SC.Store(BASE, http=FakeHTTP(None, fail="raise"), cache_dir=Path(tmp_path) / "c", mode="snapshot",
                  now=lambda: NOW, offline=True)
    assert st.lookup(*PART) is None and st.trouble, st.trouble
    assert SC.problems(built_from(root), st)[0][0].get("unchecked")


# ---------------------------------------------------------------- S1: what makes a record "confirmed"
def _recs(monkeypatch):
    """(a standard-table record, a KiCad-library record, the KiCad one as a datasheet read by model-a), by alice."""
    from ecadlib import store_record as SR
    from tests.test_store_record import AT, _kicad, _offline, _standard, as_read
    _offline(monkeypatch)
    items, base = _standard()
    std = SR.from_item(items["RES-0603-10k"], base, by="alice", at=AT)
    items, base = _kicad()
    kicad = SR.from_item(items["TPS1234DSGR"], base, by="alice", at=AT)
    return std, kicad, as_read(kicad, "model-a")


def _second(rec, by="bob", model=None, **kw):
    """rec with a second matching build entry by `by` (model: the reader model it names)."""
    from ecadlib import store_record as SR
    e = dict(rec["evidence"][0], by=by, at="2026-11-25T08:00:00Z")
    if model:
        e["reader"] = {"provider": "any", "model": model}
    e.update(kw)
    return SR.add_evidence(rec, e)


@lite
def test_two_runs_of_the_same_code_on_the_same_input_do_not_confirm(tmp_path, monkeypatch):
    """S1 (a): two people who ran ecadlib's standard table, or took the same KiCad entry, made one build twice."""
    from ecadlib import store_record as SR
    std, kicad, read = _recs(monkeypatch)
    for rec in (std, kicad):
        assert rec["evidence"][0]["reader"] is None and not SR.builds_can_confirm(rec)
        two = _second(rec)
        assert SR.validate(two) == [] and len({e["by"] for e in two["evidence"]}) == 2
        assert SR.level(two) == SR.level(two, maintainers={"alice", "bob"}) == "checked"
        assert SR.level(_second(rec, model="model-b")) == "checked"         # whatever reader an entry names
        assert SR.level(SR.add_evidence(rec, dict(rec["evidence"][0], kind="signoff", by="maint"))) == "confirmed"
    half = copy_of(read)
    half["symbol"].update(kicad["symbol"])                                     # the symbol a KiCad entry, the land read
    for e in half["evidence"]:
        e["claims"] = SR.claims_hash(half)
    assert SR.level(_second(half, model="model-b")) == "checked"
    # a datasheet read: two contributors, two reader models
    assert SR.builds_can_confirm(read) and SR.level(read) == "checked"
    assert SR.level(_second(read, model="model-b")) == "confirmed"
    assert SR.level(_second(read, model="model-a")) == "checked"              # the same reader on the same PDF
    assert SR.level(_second(read, model=" Model-A ")) == "checked"
    assert SR.level(_second(read, reader={"provider": "other", "model": "model-a"})) == "checked"
    assert SR.level(_second(read, reader=None)) == "checked"                  # a reader nobody names
    assert SR.level(_second(read, reader={"provider": "x", "model": ""})) == "checked"
    assert SR.level(_second(read, by="alice", model="model-b")) == "checked"  # one contributor, two models
    assert SR.level(_second(read, by="alice", model="model-b"), maintainers={"alice"}) == "confirmed"
    assert SR.level(_second(read, by="alice", model="model-a"), maintainers={"alice"}) == "checked"
    assert SR.level(_second(read, model="model-b"), trusted={"alice"}) == "checked"
    assert SR.level(dict(_second(read, model="model-b"), status="disputed")) == "checked"


@lite
def test_a_build_by_an_old_ecadlib_does_not_confirm(tmp_path, monkeypatch):
    """S1 (b): the oldest ecadlib whose builds confirm is stated in the code."""
    from ecadlib import store_record as SR
    import ecadlib
    _, _, read = _recs(monkeypatch)
    assert SR._version(ecadlib.__version__) >= SR._version(SR.MIN_CONFIRM_ECADLIB) > (0,)
    assert SR.level(_second(read, model="model-b")) == "confirmed"
    for old in ("0.1.0", "0.4.0", "0.4", "", "newest", "v9", None, 7, "9"):
        two = _second(read, model="model-b", ecadlib=old)
        assert SR.level(two) == "checked", old
        assert "older than" in SR.uncounted(two, two["evidence"][1]), old
    first_old = copy_of(read)
    first_old["evidence"][0]["ecadlib"] = "0.3.9"
    assert SR.level(_second(first_old, model="model-b", ecadlib=ecadlib.__version__)) == "checked"
    assert SR.level(_second(read, model="model-b", ecadlib="99.0.0")) == "confirmed"
    monkeypatch.setattr(SR, "MIN_CONFIRM_ECADLIB", "99.0.0")                 # a release that changed a source choice
    assert SR.level(_second(read, model="model-b")) == "checked"
    assert SR.level(SR.add_evidence(read, dict(read["evidence"][0], kind="signoff", by="maint"))) == "confirmed"


@lite
def test_a_record_made_before_builds_recorded_their_claims_is_not_confirmed(tmp_path, monkeypatch):
    """S1 / S4: an entry without `claims` (every record made before the field) never counts toward confirmed."""
    from ecadlib import store_record as SR
    _, kicad, read = _recs(monkeypatch)
    assert kicad["evidence"][0]["claims"] == SR.claims_hash(kicad)             # new records carry it
    old = copy_of(read)
    del old["evidence"][0]["claims"]
    two = _second(old, model="model-b")
    assert SR.validate(two) == [] and all("claims" not in e for e in two["evidence"])
    assert SR.level(two) == "checked"
    assert SR.level(_second(old, model="model-b", claims=SR.claims_hash(old))) == "checked"   # one of two is not two
    assert SR.level(_second(read, model="model-b", claims=None)) == "checked"
    assert any("claims" in p for p in SR.validate(_second(read, model="model-b", claims="xyz")))
    SR.rehash(two)
    assert all("claims" not in e for e in two["evidence"]) and SR.level(two) == "checked"


@lite
def test_a_build_confirms_only_the_sources_spec_and_package_it_was_made_with(tmp_path, monkeypatch):
    """S4: what only the first contributor said (where the part came from, its spec, package, body height) decides
    holds on the computer that uses the record: a second build that was not made with the same does not confirm."""
    from ecadlib import store_record as SR
    _, _, read = _recs(monkeypatch)
    base = SR.claims_hash(read)
    for change in (lambda r: r["footprint"].update(spec={"kind": "chip", "L": 9.9}),
                   lambda r: r["body"].update(height_mm=(r["body"]["height_mm"] or 1.0) + 0.5),
                   lambda r: r["part"].update(package="SOMETHING-ELSE"),
                   lambda r: r["footprint"].update(source="standard:Lib:Name"),
                   lambda r: r["symbol"].update(source="kicad:Lib:Name")):
        theirs = copy_of(read)
        change(theirs)
        assert SR.claims_hash(theirs) != base
        entry = dict(theirs["evidence"][0], by="bob", reader={"provider": "x", "model": "model-b"},
                     claims=SR.claims_hash(theirs))
        two = SR.add_evidence(read, entry)                                    # same pads, pins and drawing: merged
        assert len(two["evidence"]) == 2 and SR.level(two) == "checked"
        assert "other sources" in SR.uncounted(two, two["evidence"][1])
    assert SR.level(_second(read, model="model-b")) == "confirmed"


@lite
def test_store_repo_says_when_a_merged_build_does_not_confirm(tmp_path, monkeypatch):
    from ecadlib import store_record as SR
    from tests.test_store_repo import TPS, put, rec_of, run, store, tree
    from tests.test_store_record import _offline
    _offline(monkeypatch)
    # a KiCad part: bob's build merges, the store says why it confirms nothing
    root = store(Path(tmp_path) / "k", rec_of(by="alice"))
    code, out = run("add", root, put(Path(tmp_path) / "bob.json", rec_of(by="bob", at="2026-11-25T08:00:00Z")),
                    "--author", "bob")
    assert code == 0 and "another build does not confirm it" in out and "makes" not in out, out
    assert SC.Store(str(root)).lookup(*TPS).level == "checked"
    # a datasheet read: an entry that attests other claims than its own file's is refused; an old ecadlib's is noted
    root = store(Path(tmp_path) / "r", rec_of(by="alice", model="model-a"))
    before = tree(root)
    bad = rec_of(by="bob", at="2026-11-25T08:00:00Z", model="model-b")
    bad["evidence"][0]["claims"] = "0" * 32
    code, out = run("add", root, put(Path(tmp_path) / "bad.json", bad), "--author", "bob")
    assert code == 1 and "claims that are not this file's" in out and tree(root) == before, out
    old = rec_of(by="bob", at="2026-11-25T08:00:00Z", model="model-b")
    old["evidence"][0]["ecadlib"] = "0.1.0"
    code, out = run("add", root, put(Path(tmp_path) / "old.json", old), "--author", "bob")
    assert code == 0 and "does not count toward confirmed" in out and "older than" in out, out
    assert SC.Store(str(root)).lookup(*TPS).level == "checked"
    code, out = run("add", root, put(Path(tmp_path) / "carol.json", rec_of(by="carol", at="2026-11-26T08:00:00Z",
                                                                         model="model-c")), "--author", "carol")
    assert code == 0 and "makes ACME|TPS1234DSGR confirmed" in out, out
    h = SC.Store(str(root)).lookup(*TPS)
    assert h.level == "confirmed" and SC.decide(h) == "use"


# ---------------------------------------------------------------- S5: a second account is not a second build
@lite
def test_a_new_store_counts_only_its_maintainers_evidence(tmp_path, monkeypatch):
    from ecadlib import store_repo as SR2
    from tests.test_store_repo import TPS, put, rec_of, run
    from tests.test_store_record import AT, _offline
    _offline(monkeypatch)
    for maint in ((), ("oli",)):
        root = Path(tmp_path) / f"s{len(maint)}"
        SR2.init(root, name="t", maintainers=maint, at=AT, log=lambda *a: None)
        meta = json.loads((root / "store.json").read_text(encoding="utf-8"))
        assert meta["trusted"] == list(maint) and meta["trusted"] is not None
        for i, (by, model) in enumerate((("alice", "model-a"), ("mallory2", "model-b"))):   # one person, two accounts
            assert run("add", root, put(Path(tmp_path) / f"{len(maint)}{i}.json", rec_of(by=by, model=model)),
                       "--author", by)[0] == 0
        h = SC.Store(str(root)).lookup(*TPS)
        assert h and h.level == "checked" and SC.decide(h) == "second-opinion"
        SR2._write(root / "store.json", dict(meta, trusted=list(maint) + ["alice", "mallory2"]))   # a maintainer's call
        assert run("index", root)[0] == 0
        assert SC.Store(str(root)).lookup(*TPS).level == "confirmed"


# ---------------------------------------------------------------- S1 (c): what a run does with a hit
@lite
def test_decide_uses_only_a_record_the_runs_own_sources_cannot_make(tmp_path, monkeypatch):
    from ecadlib import store_record as SR
    std, kicad, read = _recs(monkeypatch)
    hit = lambda rec, level="confirmed": SC.Hit(rec, rec["key"]["key"], "x" * 32, 1, level, "active", "s" * 64)
    for rec in (std, kicad):
        assert SC.builds_here(rec)
        assert SC.decide(hit(rec)) == SC.decide(hit(rec, "checked"), "checked") == "second-opinion"
        assert SC.decide(hit(rec), "off") == "skip"
    assert not SC.builds_here(read) and SC.decide(hit(read)) == "use"
    assert SC.decide(hit(read, "checked")) == "second-opinion" and SC.decide(hit(read, "checked"), "checked") == "use"
    for junk in (None, {}, [], "x", {"symbol": None, "footprint": None}):
        assert SC.builds_here(junk)


@lite
def test_a_part_built_from_a_record_is_held_once_its_builds_no_longer_confirm(tmp_path, monkeypatch):
    """S1 (b): after a release raises MIN_CONFIRM_ECADLIB, a store whose index was written by an older ecadlib still
    says "confirmed". The part built from that record is judged by the record itself, as a lookup judges it."""
    from ecadlib import store_record as SR
    from tests.test_store_repo import TPS, rec_of, store
    from tests.test_store_record import _offline
    _offline(monkeypatch)
    root = store(tmp_path, rec_of(by="alice", model="model-a"), rec_of(by="bob", model="model-b"))
    st = SC.Store(str(root))
    h = st.lookup(*TPS)
    assert h.level == "confirmed" and SC.decide(h) == "use"
    item = {"name": "U1", "source": {"symbol": h.source, "footprint": h.source}, "store": {"keys": {h.key_id: h.key}}}
    assert SC.problems(item, st) == []
    monkeypatch.setattr(SR, "MIN_CONFIRM_ECADLIB", "99.0.0")
    st = SC.Store(str(root))                                       # the same files, the index still says confirmed
    assert st.entry(h.key_id, h.key)["level"] == "confirmed"
    again = st.lookup(*TPS)
    assert again.level == "checked" and SC.decide(again) == "second-opinion"
    probs = SC.problems(item, st)
    assert len(probs) == 1 and "is now only checked" in probs[0][1], probs
    assert SC.problems(item, SC.Store(str(root), accept="checked")) == []     # (accept = "checked" takes one build)
