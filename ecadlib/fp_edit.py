"""Edit a held part's datasheet footprint by hand: rename pads, join pads on one net. The check stays as strict as it is.

    ecadlib fp-edit PLAN --part P show                     the pad table as read, with the check's problems
    ecadlib fp-edit PLAN --part P rename OLD=NEW [...]     renumber pads (the symbol pin with that number follows)
    ecadlib fp-edit PLAN --part P same-net A,B[,C] [...]   pads on one net, which may overlap
    ecadlib fp-edit PLAN --part P hole [MM]                confirm the through-hole size (default: the IPC-2222 one)
    ecadlib fp-edit PLAN --part P undo                     drop this part's edits

A pad table the datasheet reader returned can fail the pad-table check (footprint_adv.check_pad_table) for reasons
a person can settle from the datasheet: a connector that names its pads T, R, S instead of 1, 2, 3 (every footprint
needs a pad 1 or A1, so a person picks which pad is 1), or two pads that touch because they are one net. The check
is never relaxed for that part; the edit changes the table it checks. A through-hole part whose datasheet prints no
hole is held with an IPC-2222 hole suggested (datasheet.ipc_hole); `hole` confirms it (or another size), every pin
gets that hole and KiCad's pad around it, and the hold lifts. Each command prints the result of the check on
the edited table, so `show` -> `rename` -> `show` is the loop.

Edits live in <plan dir>/footprint_edits.json ({part: {rename: {old: new}, same_net: [[..]], hole: mm, by, at, read}}) and
are applied every time the librarian builds the part from the datasheet answer they were made on (`read`: its pads and
pin names; librarian.put_datasheet), so a re-run of the librarian on the plan builds it. Another read of the part (the
BOM's link put right, a new PDF) is built as read and held until the edit is made again or dropped (other_read). The
edit is noted in the part's review notes, with who made it.
API: load(base), apply(edits, res) -> (res, notes), table(plan, part, edits) -> {pads, problems, ...}."""
import argparse, contextlib, copy, datetime, json, re, sys
from pathlib import Path

from .fsutil import write_text_atomic

FILE = "footprint_edits.json"
from .fsutil import plain_stem as _safe        # datasheet.write's file names


def _base(plan):
    p = Path(plan)
    return p.parent if p.suffix.lower() == ".json" else p


WAIT_SAY = 2.0           # seconds an edit waits for the plan's lock before it says that it is waiting


class DamagedEdits(ValueError):
    """footprint_edits.json is there and cannot be used: unreadable, cut off, or not a JSON object of parts."""


def load(base):
    """The hand edits saved beside the plan, {} when there is no file. A file that is there and cannot be read (cut
    off by a sync tool or a full disk, or some other JSON) is DamagedEdits naming it: read as "no edits", the next
    edit would save over every other part's edits."""
    f = Path(base) / FILE
    try:
        text = f.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:              # unreadable, a folder in its place, not UTF-8
        raise DamagedEdits(_damaged(f, type(e).__name__)) from None
    try:
        edits = json.loads(text)
    except (ValueError, RecursionError):
        raise DamagedEdits(_damaged(f, "it is not whole JSON")) from None
    if not isinstance(edits, dict) or not all(isinstance(v, dict) for v in edits.values()):
        raise DamagedEdits(_damaged(f, "it is not a list of edits by part"))
    for part, e in edits.items():                   # each edit as edit() saves it: apply() reads them as such
        why = _wrong_shape(e)
        if why:
            raise DamagedEdits(_damaged(f, f"{str(part)[:60]!r}: {why}"))
    return edits


def _wrong_shape(e):
    """What in one part's saved edit is not the shape edit() writes (rename {old: new}, same_net [[pad, pad ...]],
    hole a number), or None."""
    name = lambda v: isinstance(v, (str, int, float)) and not isinstance(v, bool)
    ren, nets, hole = e.get("rename"), e.get("same_net"), e.get("hole")
    if ren is not None and not (isinstance(ren, dict) and all(name(v) for v in ren.values())):
        return "its \"rename\" is not a list of old and new pad numbers"
    if nets is not None and not (isinstance(nets, list) and all(isinstance(g, list) and all(isinstance(p, str) for p in g)
                                                                for g in nets)):
        return "its \"same_net\" is not a list of pad groups"
    if hole is not None and not name(hole) or isinstance(hole, str):
        return "its \"hole\" is not a number"
    read = e.get("read")
    if read is not None and not (isinstance(read, dict) and isinstance(read.get("pads"), list) and
                                 all(isinstance(r, list) and len(r) == 7 for r in read["pads"]) and
                                 isinstance(read.get("pins"), dict)):
        return "its \"read\" is not the pads and pins of a datasheet read"
    return None


def _damaged(f, why):
    return (f"{f} cannot be read ({why}), so the footprint edits made by hand are not known and nothing is saved over "
            "it. Put back a good copy, or move the file away to start with no edits (each part's edits are then made "
            "again with `ecadlib fp-edit`)")


def save(base, edits):
    write_text_atomic(Path(base) / FILE, json.dumps(edits, indent=2, sort_keys=True) + "\n")


@contextlib.contextmanager
def _locked(plan):
    """The plan's lock (approvals.plan_lock_dir: the one sign-offs take) around one read-change-write of the edits
    file: the CLI and the ecadlib page (an edit asked over MCP) can save at once, and neither's edit is lost."""
    from .approvals import plan_lock_dir
    from .fsutil import plan_lock
    where = plan_lock_dir(_base(plan) / "plan.json")
    with plan_lock(where, wait=True, timeout=WAIT_SAY) as got:
        if got:
            yield
            return
    # held by a long command (the librarian keeps it while it builds): said once, then waited for
    print("ecadlib fp-edit: waiting for another ecadlib command to finish with this plan (the edit is saved as soon "
          "as it does) ...", file=sys.stderr, flush=True)
    with plan_lock(where, wait=True):
        yield


def for_part(edits, *names):
    return next((edits[n] for n in names if n and n in edits), None)


_ARRAY_KEYS = ("count", "dx", "dy", "first_number", "number_step", "prefix", "x", "y")


def _array_pads(a):
    """One pad_table array as explicit pad rows (the numbers and positions footprint_adv._expand_table gives it)."""
    step, first = a.get("number_step", 1), a.get("first_number", 1)
    keep = {k: v for k, v in a.items() if k not in _ARRAY_KEYS}
    return [dict(keep, number=f"{a.get('prefix', '')}{first + k * step}", x=a["x"] + k * a.get("dx", 0),
                 y=a["y"] + k * a.get("dy", 0)) for k in range(a["count"])]


def _array_numbers(t):
    return {str(p["number"]) for a in t.get("arrays") or [] for p in _array_pads(a)}


def _expand_arrays(t, numbers):
    """Turn every array that makes a pad in `numbers` into explicit pads, so a rename reaches those pads too."""
    keep = []
    for a in t.get("arrays") or []:
        rows = _array_pads(a)
        if any(str(p["number"]) in numbers for p in rows):
            t.setdefault("pads", []).extend(rows)
        else:
            keep.append(a)
    if "arrays" in t:
        t["arrays"] = keep


NO_TABLE = "this footprint was not read as a pad table"

# a pad name holds none of the marks that split an edit: "1=9, 2=8" given as one pair would rename pad 1 to "9, 2=8",
# and "1,2; 3,4" given as one group would join pads 1 and 4 (review of the MCP edit_footprint tool, 2026-12-01)
_SPLIT = re.compile(r"[,;=\s]")


def rename_pairs(pairs):
    """[(old, new)] from items 'OLD=NEW', one pair per item; ValueError for anything else."""
    out = []
    for pr in pairs or []:
        old, eq, new = str(pr).partition("=")
        old, new = old.strip(), new.strip()
        if not eq or not old or not new or _SPLIT.search(old) or _SPLIT.search(new):
            raise ValueError(f"rename {str(pr)!r}: one OLD=NEW per item, e.g. T=1 (a pad name has no space, ',', ';' "
                             "or '=')")
        out.append((old, new))
    if not out:
        raise ValueError("rename: give at least one OLD=NEW, e.g. T=1")
    return out


def net_groups(groups):
    """[[pad, ...]] from items 'A,B[,C...]', one group per item; ValueError for anything else."""
    out = []
    for g in groups or []:
        pads = [x.strip() for x in str(g).split(",")]
        if len(pads) < 2 or any(not x or _SPLIT.search(x) for x in pads):
            raise ValueError(f"same-net {str(g)!r}: one group per item, two or more pads split by commas, e.g. 1,26")
        out.append(pads)
    if not out:
        raise ValueError("same-net: give at least two pads per group, e.g. 1,26")
    return out


def _renames(ren, res):
    """The renames of an edit that this read allows -> ({old: new}, a note for each kind of rename that is skipped)."""
    ren, notes = {str(k): str(v) for k, v in (ren or {}).items()}, []
    if not ren:
        return ren, notes
    t, have = (res.get("spec") or {}).get("pad_table") or {}, _numbers(res)
    gone = [k for k in ren if k not in have]
    if not t:                                             # no pads to rename: the symbol's pins alone would move
        notes.append(NO_TABLE + ": rename skipped (" + ", ".join(f"{k} -> {v}" for k, v in ren.items()) + ")")
        ren = {}
    elif gone:                                            # renaming only the symbol pin would cross pin and pad
        notes.append("rename skipped, no such pad: " + ", ".join(f"{k} -> {ren[k]}" for k in gone))
        ren = {k: v for k, v in ren.items() if k in have}
    skipped = {}
    while t:                                              # until no clash is left: a rename skipped keeps its pad's
        lands = {}                                        # number, which another rename may then land on (T->1 with
        for n in have:                                    # 1->2 skipped: two pads 1; compartmental testing round 2)
            lands.setdefault(ren.get(n, n), []).append(n)
        clash = sorted(k for k in ren if len(lands.get(ren[k], [])) > 1)
        if not clash:
            break
        skipped.update({k: ren[k] for k in clash})
        ren = {k: v for k, v in ren.items() if k not in clash}
    if skipped:                                           # two pins on one number: one net, a short nobody asked for
        notes.append("rename skipped, the new number is another pad's: " + ", ".join(f"{k} -> {v}" for k, v in
                                                                                     skipped.items())
                     + " (to put pads on one net, use same-net)")
    pins = {str(p.get("num")) for p in (res.get("symbol") or {}).get("pins") or []}
    twice = sorted(k for k, v in ren.items() if k in pins and v in pins and v not in ren)
    if twice:                                             # pin k would take the number pin v keeps: two pins, one number
        notes.append("rename skipped, the new number is another symbol pin's: "
                     + ", ".join(f"{k} -> {ren[k]}" for k in twice) + " (rename that pin too, or use same-net)")
        ren = {k: v for k, v in ren.items() if k not in twice}
    return ren, notes


def _numbers(res):
    """The pad numbers of a read's pad table (a row without one is "None")."""
    t = (res.get("spec") or {}).get("pad_table") or {}
    return {str(p.get("number")) for p in t.get("pads") or []} | _array_numbers(t)


def renumbered(res, was, now):
    """{a pad's number with the rename `was` made: its number with the rename `now` made}, for every pad of a read."""
    was, now = _renames(was, res)[0], _renames(now, res)[0]
    return {was.get(n, n): now.get(n, n) for n in _numbers(res) - {"", "None"}}


def joined(part, res, groups, was, now):
    """The groups of a same-net edit, written with the rename `was` made, under the numbers `now` gives the pads.
    ValueError for a pad that is not there: it would be saved and do nothing."""
    names, groups = renumbered(res, was, now), net_groups(groups)
    gone = list(dict.fromkeys(p for g in groups for p in g if p not in names))
    if gone:
        raise ValueError(f"same-net: {part} has no pad {', '.join(gone)}: nothing saved (its pads: "
                         + ", ".join(sorted(names, key=lambda n: (len(n), n))[:40]) + ")")
    return [[names[p] for p in g] for g in groups]


def made_on(res):
    """What a person has before them when they edit a read {spec, symbol}: {"pads": [[number, kind, x, y, w, h, hole] ...]
    of its pad table in mm (y up, seen from above), "pins": {number: name}}."""
    from . import footprint_adv as FA
    t = (res.get("spec") or {}).get("pad_table") or {}
    f, turn = FA.UNIT.get(t.get("unit", "mm"), 1.0), -1 if t.get("view", "top") == "bottom" else 1
    up = 1 if t.get("y_axis", "up") == "up" else -1
    mm = lambda v, by=1: round(v * f * by, 3) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    pads = [[str(p.get("number")), _pad_kind(p, None), mm(p.get("x"), turn), mm(p.get("y"), up), mm(p.get("d") or p.get("w")),
             mm(p.get("d") or p.get("h")), mm(p.get("drill"))] for p in FA._expand_table(t)]
    return {"pads": sorted(pads, key=str), "pins": {str(p.get("num")): str(p.get("name") or "") for p in
                                                    (res.get("symbol") or {}).get("pins") or []}}


def _moved(was, now, edit):
    """What a pad or pin of the read `now` (made_on) is that it was not in the read `was` -> text or "". Numbers printed
    in inches may come back rounded another way: a pad within a tenth of its shorter side (at most 0.1 mm) is the same."""
    numbers = lambda read: sorted(r[0] for r in read["pads"])
    if numbers(was) != numbers(now):
        some = lambda n: ", ".join(n[:8]) + (" ..." if len(n) > 8 else "") if n else "none"
        return f"its pads were {some(numbers(was))} and are {some(numbers(now))} now"
    say, hole = lambda v: "?" if v is None else f"{v:g}", lambda v: "no hole printed" if v is None else f"a {v:g} mm hole"
    for a, b in zip(was["pads"], now["pads"]):
        near = max(0.01, min([0.1] + [0.1 * v for v in a[4:6] if v]))
        same = [x == y if x is None or y is None else abs(x - y) <= near for x, y in zip(a[2:], b[2:])]
        if a[1] != b[1] or not all(same):
            what = ("is no longer the same kind of pad" if a[1] != b[1] else
                    f"was at {say(a[2])}, {say(a[3])} mm and is at {say(b[2])}, {say(b[3])} mm now" if not all(same[:2]) else
                    f"was {say(a[4])} x {say(a[5])} mm and is {say(b[4])} x {say(b[5])} mm now" if not all(same[2:4]) else
                    f"had {hole(a[6])} and has {hole(b[6])} now")
            return f"pad {a[0]} {what}"
    plain = lambda n: re.sub(r"[^a-z0-9+-]", "", str(n or "").casefold())
    ren = edit.get("rename") or {}
    for n in dict.fromkeys([*map(str, ren), *map(str, ren.values()), *(p for g in edit.get("same_net") or [] for p in g)]):
        if n in was["pins"] and n in now["pins"] and plain(was["pins"][n]) != plain(now["pins"][n]):
            return f"pin {n} was {was['pins'][n] or 'unnamed'} and is {now['pins'][n] or 'unnamed'} now"
    return ""


def other_read(edit, res):
    """Why the hand edit of a part is not one of this datasheet read, "" when it is (or none is saved). An edit says what a
    person saw on one read; crossed pads renamed there cross the pads of a later, right read (stress test 2026-12-22 R6:
    the BOM's link put right, the part went out ready and wrong)."""
    if not edit:
        return ""
    was = edit.get("read")
    try:
        why = _moved(was, made_on(res), edit) if was else "an older ecadlib saved it without the read it was made on"
    except (KeyError, TypeError, ValueError) as e:            # a table that cannot be laid out: not known to be the same
        why = f"this read's pad table cannot be compared: {type(e).__name__}"
    said = [f"rename {' '.join(f'{a}={b}' for a, b in edit['rename'].items())}"] if edit.get("rename") else []
    said += [f"same-net {' '.join(','.join(g) for g in edit['same_net'])}"] if edit.get("same_net") else []
    said += [f"hole {edit['hole']:g}"] if edit.get("hole") else []
    who = ", ".join(str(x) for x in (edit.get("by"), edit.get("at")) if x)
    return why and (f"footprint edit: the one saved by hand ({'; '.join(said) or 'nothing'}{'; ' + who if who else ''}) was made "
                    f"on another read of the datasheet ({why}), so it is not used and the land is built as read: compare it "
                    "with the datasheet, then make the edit again or drop it (ecadlib fp-edit)")


def stamp(edit):
    """An edit in a few letters, kept in a part's build record (st["edit"]): an edit made since then is not built yet."""
    import hashlib
    return hashlib.sha1(json.dumps(edit, sort_keys=True).encode()).hexdigest()[:12] if edit else ""


def unbuilt(edit, st):
    """True when a part was built with another hand edit than the one saved for it now (made, changed or dropped since):
    the librarian builds it again. An edit of an older ecadlib, which kept no `read`, was built when it was made."""
    built = st.get("edit") or next((t for t in st.get("tried") or [] if str(t).startswith("footprint edited: ")), "")
    return bool(built) if not edit else bool(edit.get("read")) and stamp(edit) != built


def apply(edit, res):
    """A datasheet result {spec, symbol, ...} with one part's edit applied (a copy) -> (res, notes). Ask other_read first:
    an edit made on another read is not used."""
    if not edit:
        return res, []
    res = copy.deepcopy(res)
    ren = {str(k): str(v) for k, v in (edit.get("rename") or {}).items()}
    notes = []
    spec, sym = res["spec"], res.get("symbol") or {}
    if ren:
        t = spec.get("pad_table") or {}
        _expand_arrays(t, set(ren))
        ren, notes = _renames(ren, res)
        for p in t.get("pads") or []:
            if str(p.get("number")) in ren:
                p["number"] = ren[str(p["number"])]
        for p in sym.get("pins") or []:
            if str(p.get("num")) in ren:
                p["num"] = ren[str(p["num"])]
        if spec.get("same_net"):
            spec["same_net"] = [[ren.get(str(n), str(n)) for n in g] for g in spec["same_net"]]
        if ren:
            notes.append("pads renamed by hand: " + ", ".join(f"{a} -> {b}" for a, b in ren.items()))
    if edit.get("same_net"):
        from .datasheet import same_net_from_pins
        spec["same_net"] = same_net_from_pins([], (spec.get("same_net") or []) + edit["same_net"])
        notes.append("pads on one net by hand: " + "; ".join(",".join(g) for g in edit["same_net"]))
    if edit.get("hole"):
        notes.append(_set_hole(spec, float(edit["hole"])))
    who = f" ({edit.get('by')}, {edit.get('at')})" if edit.get("by") else ""
    return res, [f"footprint edited: {n}{who}" for n in notes]


def applied(notes):
    """Whether apply() really made an edit: its notes also say what it skipped (no such pad, the number is taken), and a
    skipped edit changes nothing, so it settles nothing (audit 2026-12-21 REL-11)."""
    return any("rename skipped" not in n for n in notes)


def left_open(edit, res):
    """The checks this read still fails that can build the part wrong (ds_route.hold_reasons) and that the edit says
    nothing about: a body read from another row of the table, an exposed pad left out. Settled: the pad table's own
    errors (building asks them again of the edited table), a line about the holes once the hole is confirmed, and
    pads that would short once they are said to be one net."""
    from . import ds_route as DR
    return [h for h in DR.hold_reasons(res) if not str(h).startswith("pad_table:")
            and not (edit.get("hole") and re.search(r"(?i)\b(?:drill|holes?)\b", str(h)))
            and not (edit.get("same_net") and DR.SHORTS.match(str(h)))]


def _pad_kind(e, default):
    """table_layout's kind for a pad_table row: its type, else through-hole when it or the default pad has a drill."""
    m = dict(default or {}, **{k: v for k, v in e.items() if v is not None})
    return m.get("type") or ("tht" if m.get("drill") else "smd")


def _set_hole(spec, mm):
    """A confirmed hole (mm) on every through-hole pin: the drill set, the read's guessed pad sizes dropped so KiCad's
    ring is put round it (footprint_adv.tht_pad_size), and the hole no longer listed as unresolved -> the note.
    Which rows are through-hole is worked out as table_layout does, before the edit, so an SMD pad with no type of its
    own (a connector's MP tab) keeps its kind and size; when such a pad would take a drill put on the default pad, the
    drill goes on each through-hole row instead."""
    from . import datasheet as D, footprint_adv as FA
    spec["drill"] = mm
    t = spec.get("pad_table") or {}
    none = ""
    if t:
        f = FA.UNIT[t.get("unit", "mm")]
        drill = round(mm / f, 6)
        dp = t.setdefault("default_pad", {})
        rows = list(t.get("arrays") or []) + list(t.get("pads") or [])
        kinds = [_pad_kind(e, dp) for e in rows]
        tht = [e for e, k in zip(rows, kinds) if k == "tht"]
        other = [e for e, k in zip(rows, kinds) if k != "tht"]
        on_default = not any(e.get("type") is None and e.get("drill") is None for e in other)
        sizes = ("d", "w", "h", "shape")
        for e, k in zip(rows, kinds):                 # an SMD pad or mounting hole sized by the default keeps its size
            unsized = e.get("d") is None and (e.get("w") is None or e.get("h") is None)
            if k != "tht" and not e.get("polygon") and (unsized or dp.get("type") in (None, k)):
                e.update({s: dp[s] for s in sizes if e.get(s) is None and dp.get(s) is not None})
        slot = dp.get("drill_h") is not None
        for k in sizes:                               # the default pad now sizes through-hole pads only
            dp.pop(k, None)
        if on_default:
            dp["drill"] = drill
            dp.pop("drill_h", None)
        for e in tht:
            if not on_default or e.get("drill") is not None:
                e["drill"] = drill                    # (a pad with no drill of its own takes the default's)
            if slot and not on_default:
                e["drill_h"] = drill                  # round, over the default's slot
            else:
                e.pop("drill_h", None)
            if not e.get("polygon"):                  # a polygon pad's copper is its outline
                for k in sizes:
                    e.pop(k, None)
        if rows and not tht:
            none = "; the pad table has no through-hole pad, so no pad takes it"
    # the hole is settled; with no pad table read, its land / pad table is still blank (the pin positions)
    spec["unresolved"] = [u for u in spec.get("unresolved") or [] if not D.HOLES_UNREAD.match(str(u))
                          or not t and re.match(r"\s*(land|pad)", str(u), re.I)]
    ipc = D.ipc_hole(spec)
    how = " (the IPC-2222 suggestion)" if ipc and abs(ipc - mm) < 1e-6 else ""
    if none:
        return f"hole confirmed by hand: {mm:g} mm{how}{none}"
    return f"hole confirmed by hand: {mm:g} mm{how}, the pads sized round it by KiCad's rule"


def plan_name(plan, part):
    """The plan's own name for --part: as typed, else the one plan item it names in another case or punctuation
    (ch340c, ABC_DEF_12 for ABC/DEF:12). The librarian looks an edit up by the plan's name, so an edit saved under
    another spelling would never be applied."""
    try:
        items = json.loads((_base(plan) / "plan.json").read_text(encoding="utf-8"))
        names = [str(i["name"]) for i in items if isinstance(i, dict) and i.get("name")]
    except (OSError, ValueError, TypeError):
        return part
    if part in names:
        return part
    for same in (lambda n: n.casefold() == part.casefold(), lambda n: _safe(n).casefold() == _safe(part).casefold()):
        hit = [n for n in names if same(n)]
        if len(hit) == 1:
            return hit[0]
    return part


def read(plan, part):
    """The part's last datasheet answer in <plan dir>/datasheet -> {spec, symbol} (raises FileNotFoundError)."""
    d = _base(plan) / "datasheet"
    sym = None
    import hashlib                                    # datasheet.write: a part whose file name another part has
    own = f"{_safe(part)}-{hashlib.sha1(str(part).encode()).hexdigest()[:6]}"   # ('COM1' and 'COM1_') gets a hash
    for f in (d / f"{own}.json", d / f"{own}.symbol.json", d / f"{_safe(part)}.json", d / f"{_safe(part)}.symbol.json"):
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(v, dict) and "pins" in v and "package_type" not in v and str(v.get("name") or part).casefold() == str(part).casefold():
            sym = v
            break
    if sym is None:
        raise FileNotFoundError(f"no datasheet answer for {part} in {d} (only parts read from a datasheet can be edited)")
    fp = _safe(sym["footprint"])
    for f in (d / f"{fp}.{_safe(sym['name'])}.json", d / f"{fp}.json", d / f"{fp}.package.json"):
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(v, dict) and "package_type" in v:
            return {"spec": v, "symbol": sym}
    raise FileNotFoundError(f"no package spec {sym['footprint']} for {part} in {d}")


def table(plan, part, edits=None):
    """The edited pad table and what the check says about it."""
    from . import footprint_adv as FA
    edits = load(_base(plan)) if edits is None else edits
    res, saved = read(plan, part), for_part(edits, part)
    other = other_read(saved, res)
    res, notes = (res, [other]) if other else apply(saved, res)
    spec = res["spec"]
    out = {"part": part, "footprint": spec["name"], "edit": saved, "notes": notes, "pads": [],
           "same_net": spec.get("same_net") or [], "pins": {str(p["num"]): p.get("name", "") for p in res["symbol"]["pins"]}}
    if not spec.get("pad_table"):
        out["problems"] = [{"level": "error", "rule": "table", "message": "this footprint was not read as a pad table: "
                                                                           "nothing to edit here (see ecadlib resolve)"}]
        return out
    try:
        pads = FA.table_layout(spec)[0]
        FA.tht_pad_size(pads, spec.get("pitch"))
        out["pads"] = [{k: p.get(k) for k in ("num", "kind", "x", "y", "w", "h", "role", "_src")} for p in pads]
        out["problems"] = FA.check_pad_table(spec, pads)
    except Exception as e:                            # a table the layout itself rejects
        out["problems"] = [{"level": "error", "rule": "layout", "message": str(e)}]
    out["axes"] = ("mm from the footprint's centre, seen from the top; x goes right, y goes down (KiCad's way): a pad above "
                   "the centre in the datasheet's drawing has a negative y here")
    out["ok"] = not any(p["level"] == "error" for p in out["problems"])
    return out


def _print(t):
    print(f"{t['part']}: {t['footprint']}")
    for n in t["notes"]:
        print(f"  {n}")
    if t["pads"]:
        print(f"  {'pad':<6} {'pin name':<12} {'kind':<10} {'x':>8} {'y':>8} {'w':>6} {'h':>6}  from")
        for p in t["pads"]:
            print(f"  {p['num'] or '(hole)':<6} {t['pins'].get(p['num'], '')[:12]:<12} {p['kind']:<10} {p['x']:>8.3f} "
                  f"{p['y']:>8.3f} {p['w']:>6.3f} {p['h']:>6.3f}  {p['_src']}")
    if t["same_net"]:
        print("  same net: " + "; ".join(",".join(g) for g in t["same_net"]))
    errs = [p for p in t["problems"] if p["level"] == "error"]
    for p in t["problems"]:
        print(f"  {p['level']}: {p['message']}")
    print("  the pad table passes the check: run the librarian on the plan again to build the part" if not errs else
          f"  {len(errs)} error(s): fix with `rename OLD=NEW` (e.g. the datasheet's pin 1 -> 1) or `same-net A,B`")


def edit(plan, part, cmd, pairs=None, groups=None, mm=None, by=None, got=None, edits=None, read_as=None, renamed=None):
    """Save one edit of a part's datasheet footprint, as the CLI and the ecadlib page (an edit asked over MCP, which
    the person allows) make it -> the edits as saved. cmd: rename (pairs "OLD=NEW"), same-net (groups "A,B"), hole (mm,
    default the IPC-2222 suggestion) or undo. by: who made it. ValueError for an edit that cannot be made
    (DamagedEdits when the edits file is there and unreadable: it is never saved over). The file is read, changed and
    written under the plan's lock; `edits` is accepted for older callers and not used. The edit belongs to the read it is
    made on: `got` (default: the part's last answer), or read_as, the made_on() of the read the person was shown; an
    earlier edit of another read is dropped first. renamed: the rename in force when the groups were written (default:
    the one in force now): the person may allow a rename and a same-net asked together in either order."""
    base = _base(plan)
    got = read(plan, part) if got is None else got
    if cmd != "undo" and not (got["spec"] or {}).get("pad_table"):
        # an edit kept for a SOIC / QFN / BGA would later rename the symbol's pins only
        raise ValueError(f"{part}: {NO_TABLE}: nothing to edit here, nothing saved (see ecadlib resolve)")
    with _locked(plan):
        # read under the lock, never a copy read before it (the `edits` a caller holds may be a moment old: saving
        # it whole would drop an edit of another part made since). A damaged file is DamagedEdits: nothing saved
        edits = load(base)
        if cmd == "undo":
            edits.pop(part, None)
            save(base, edits)
            return edits
        seen = read_as or made_on(got)
        e = dict(edits.get(part) or {})
        if e and (not e.get("read") or _moved(e["read"], seen, e)):
            e = {}
        ren = e.get("rename") or {}
        if cmd == "rename":
            e["rename"] = dict(ren, **dict(rename_pairs(pairs)))
            if e.get("same_net"):                     # pads joined before: under their new numbers from here on
                names = renumbered(got, ren, e["rename"])
                e["same_net"] = [[names.get(str(p), p) for p in g] for g in e["same_net"]]
        elif cmd == "hole":
            from .datasheet import ipc_hole
            mm = mm or ipc_hole(got["spec"])
            if not isinstance(mm, (int, float)) or isinstance(mm, bool) or not 0.1 <= mm <= 10:
                raise ValueError("hole: give the hole in mm, e.g. hole 0.8 (the read has no lead size to suggest one)")
            e["hole"] = round(mm, 3)
        elif cmd == "same-net":
            e["same_net"] = (e.get("same_net") or []) + joined(part, got, groups, ren if renamed is None else renamed, ren)
        else:
            raise ValueError(f"unknown edit {cmd!r}: rename, same-net, hole or undo")
        e.update(by=by or "", at=datetime.datetime.now().isoformat(timespec="seconds"), read=seen)
        edits[part] = e
        save(base, edits)
        return edits


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib fp-edit", description=__doc__.split("\n")[0])
    ap.add_argument("plan", help="the librarian's plan.json (or its folder)")
    ap.add_argument("--part", required=True, help="plan item / MPN")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--user", help="who you are (default: $ECADLIB_USER, then git config user.name/email)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="the pad table and the check's problems")
    r = sub.add_parser("rename", help="renumber pads: OLD=NEW ...")
    r.add_argument("pairs", nargs="+", metavar="OLD=NEW")
    s = sub.add_parser("same-net", help="pads on one net: A,B[,C] ...")
    s.add_argument("groups", nargs="+", metavar="A,B")
    h = sub.add_parser("hole", help="confirm the through-hole size in mm (default: the IPC-2222 suggestion)")
    h.add_argument("mm", nargs="?", type=float)
    sub.add_parser("undo", help="drop this part's edits")
    a = ap.parse_args(argv)
    from .approvals import identity
    base = _base(a.plan)
    a.part = plan_name(a.plan, a.part)
    try:
        edits = load(base)
        got = read(a.plan, a.part)
    except (FileNotFoundError, DamagedEdits) as e:
        print(f"ecadlib fp-edit: {e}", file=sys.stderr)
        return 2
    if a.cmd not in ("show", "undo") and not (got["spec"] or {}).get("pad_table"):
        # checked before the edit is saved: an edit kept for a SOIC / QFN / BGA would later rename the symbol's pins only
        print(f"ecadlib fp-edit: {a.part}: {NO_TABLE}: nothing to edit here, nothing saved (see ecadlib resolve)",
              file=sys.stderr)
        return 1
    if a.cmd != "show":
        try:
            edits = edit(a.plan, a.part, a.cmd, pairs=getattr(a, "pairs", None), groups=getattr(a, "groups", None),
                         mm=getattr(a, "mm", None), by=None if a.cmd == "undo" else identity(a.user, cwd=base),
                         got=got)
        except DamagedEdits as e:                   # damaged between the read above and the save
            print(f"ecadlib fp-edit: {e}", file=sys.stderr)
            return 2
        except ValueError as e:
            ap.error(str(e))
    t = table(a.plan, a.part, edits)
    if a.json:
        print(json.dumps(t, indent=1))
    else:
        _print(t)
    return 0 if t.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
