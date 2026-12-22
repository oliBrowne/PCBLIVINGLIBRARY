"""What is left of the shared store of checked parts, which was removed from ecadlib on 2026-12-15.

Nothing here contacts anything. An older ecadlib could build a part from a shared-store record (its source is then
store:<key_id>@r<rev>, and the plan item's `store` block names what the record was made from), or release a part's own
build because a record agreed with it (`store_check`, result "agreed", with the holds it lifted). Plans and librarian
states from then still load; such a part is held until a person releases it (--allow) or builds it again without the
store (`ecadlib librarian BOM --refresh PART`), because nothing can check any more whether that record was withdrawn.
A part that never used the store is left exactly as it is."""
import re

SOURCE = re.compile(r"store:([0-9a-f]{32})@r(\d+)")
GONE = ("this part came from the shared store, which ecadlib no longer has (removed on 2026-12-15), so nothing can "
        "check whether its record was withdrawn: build it again (`ecadlib librarian BOM --refresh PART`) or check it "
        "against the datasheet and release it yourself")
GONE_LIFTED = ("this part was released because a shared store record agreed with it, and ecadlib no longer has the "
               "shared store (removed on 2026-12-15): the holds it lifted are back; build it again or check it against "
               "the datasheet and release it yourself")


def parse_source(s):
    """'store:<key_id>@r<rev>' -> (key_id, rev); None for any other source."""
    m = SOURCE.fullmatch(str(s or "").strip())
    return (m[1], int(m[2])) if m else None


def origin(source, store=None, half="footprint"):
    """Where a half really came from: for a half built from a store record, the record's own source (kicad:Lib:Name,
    standard:..., datasheet, easyeda:C123) as the part's `store` block names it; for any other half its own source.
    A store half with no such block stays store:... (never taken for a KiCad part: no relaxed check, no credit)."""
    s = str(source or "")
    if parse_source(s) and isinstance(store, dict) and isinstance(store.get(half), str) and store[half]:
        return store[half]
    return s


def item_origin(item, half):
    """origin() of a plan item's (or librarian state record's) half."""
    src = (item or {}).get("source")
    s = src.get(half) if isinstance(src, dict) else (((item or {}).get(half) or {}).get("source")
                                                    if isinstance((item or {}).get(half), dict) else None)
    return origin(s, (item or {}).get("store"), half)


def depends(item):
    """What a plan item (or a librarian state record) still owes the removed store: [{"kind": "built", "key_id",
    "rev", "halves"}] for halves built from a record, and {"kind": "lifted", ..., "lifted": [holds]} for a part whose
    own build a record's agreement released, unless those holds are back already (store_check "revoked")."""
    out = {}
    item = item if isinstance(item, dict) else {}
    src = item.get("source") if isinstance(item.get("source"), dict) else None
    for h in ("symbol", "footprint"):
        half = item.get(h) if isinstance(item.get(h), dict) else {}
        p = parse_source(src.get(h) if src is not None else half.get("source"))
        if p:
            d = out.setdefault(("built",) + p, {"kind": "built", "key_id": p[0], "rev": p[1], "halves": []})
            d["halves"].append(h)
    sc = item.get("store_check")
    if isinstance(sc, dict) and sc.get("result") == "agreed" and sc.get("lifted") and not sc.get("revoked"):
        lifted = sc["lifted"] if isinstance(sc["lifted"], list) else [sc["lifted"]]
        out[("lifted", str(sc.get("key_id")), str(sc.get("rev")))] = {
            "kind": "lifted", "key_id": str(sc.get("key_id") or ""), "rev": sc.get("rev"),
            "lifted": [str(x) for x in lifted]}
    return list(out.values())


def holds(item):
    """The `verify` notes that hold a part that owes the removed store ([] for any other part): GONE for a part built
    from a record; for a part a record's agreement released, the holds that agreement lifted, back, and GONE_LIFTED.
    The text never changes, so a person's --allow keeps covering it."""
    out = []
    for d in depends(item):
        out += d["lifted"] + [GONE_LIFTED] if d["kind"] == "lifted" else [GONE]
    return list(dict.fromkeys(out))
