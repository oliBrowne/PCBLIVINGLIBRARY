"""What the datasheet's own text says of its drawings, where the look at the drawings (drawing_read) could not tell.

The look copies what is drawn and prints "for_part": "unclear", or a hole plan with its row broken, when the picture itself
does not say which of two packages, or how many holes, are this part's. Another page often does, in a table whose cells code
can read. Only tables of these forms are read, each with every cell needed; anything else says nothing (and the part is held
as before):

  package_code   the orderable parts' table: a row that begins with this very part number and gives 'NAME (CODE) | 8'
                 ('LM75AIMM/NOPB ... VSSOP (DGK) | 8'). The drawings are titled by that code and the count: DGK0008A.
  hole_row       a terminal block's product data (Phoenix Contact's sheets, in English and German): positions, rows 1, linear
                 pinning, one solder pin a potential, pitch and hole, one value each.

Neither reads the pads: they change only whose a drawing is said to be, or how many holes its broken row has, and
drawing_check compares the pads with that drawing's numbers as ever."""
import re

TITLE_CODE = re.compile(r"\s*([A-Z]{1,4})(\d{4})[A-Z]?\b")                  # DGK0008A: the code, the count in four digits


def package_code(texts, mpn):
    """(code, count) every row of the orderable parts' table that begins with this whole part number gives, or None. (ds_route.ordering_facts
    reads the same rows for the count alone and takes a number that only begins alike: LM75AIM's row is no answer for LM75AIMM.)"""
    from .ds_route import ADDENDUM_ROW
    mpn, got = str(mpn or "").strip(), set()
    for ln in (ln.split() for t in texts or () for ln in str(t).splitlines()):
        if mpn and ln[:1] == [mpn]:
            m = next(filter(None, (rx.search(" ".join(ln[1:])) for rx in ADDENDUM_ROW)), None)
            if m:                                     # (the reels' table prints the number again, in cells of another form)
                got.add((m["code"], int(m["pins"])))
    return got.pop() if len(got) == 1 else None


def by_code(drawings, code):
    """The look's answer with every drawing that carries a coded title said to be this part's or not, by the code and the count its
    order number has. Unchanged when one of the drawings has no such title (whose is it?), when the look itself said "yes" or "no" to
    any, or when the drawing of this code shows another number of pads."""
    all_ = [d for k in ("lands", "outlines") for d in drawings.get(k) or ()]
    marks = [TITLE_CODE.match(str(d.get("title") or "")) for d in all_]
    if not code or not all_ or not all(marks) or any(d.get("for_part") != "unclear" for d in all_):
        return drawings
    mine = lambda d: (lambda m: (m[1], int(m[2])) == code)(TITLE_CODE.match(str(d["title"])))
    if not any(map(mine, drawings.get("lands") or ())) or any(mine(d) and d.get("pads_drawn") != code[1] for d in all_):
        return drawings
    return dict(drawings, **{k: [dict(d, for_part="yes" if mine(d) else "no") for d in drawings.get(k) or ()] for k in ("lands", "outlines")})


_NUM = r"(\d+(?:[.,]\d+)?)"
HOLE_ROW = {                                           # the label at the start of its line, its cell the rest of the line
    "positions": rf"(?:Polzahl|Number of positions)\s+{_NUM}",
    "rows": rf"(?:Anzahl der Reihen|Number of rows)\s+{_NUM}",
    "pins": rf"(?:Anzahl L\u00f6tpins pro Potenzial|(?:Number of )?[Ss]older pins per potential)\s+{_NUM}",
    "pitch": rf"(?:Rasterma\u00df|Pitch)\s+{_NUM} mm",
    "hole": rf"(?:Bohrlochdurchmesser|Hole diameter)\s+{_NUM} mm",
    "layout": r"Pin ?layout\s+(Lineares Pinning|Linear pinning)",
}


def hole_row(texts, mpn):
    """{"positions", "pitch", "hole"} a terminal block's product data gives for its one straight row of holes, or None: every
    label of HOLE_ROW is there with one value, one row, one pin a potential, and the first page prints this part number."""
    first = str((list(texts or ()) or [""])[0])
    mpn = str(mpn or "").strip()
    if not mpn or not re.search(rf"(?<![\w-]){re.escape(mpn)}(?![\w-])", first):
        return None
    out = {}
    for k, pat in HOLE_ROW.items():
        got = {m[1] for t in texts for ln in str(t).splitlines() for m in [re.fullmatch(rf"\s*{pat}\s*", ln)] if m}
        if len(got) != 1:
            return None
        out[k] = got.pop() if k == "layout" else float(got.pop().replace(",", "."))
    if out["rows"] != 1 or out["pins"] != 1 or out["positions"] != int(out["positions"]) or out["positions"] < 2:
        return None
    return {"positions": int(out["positions"]), "pitch": out["pitch"], "hole": out["hole"]}


def by_row(drawings, row, pads):
    """The look's answer with a hole plan whose row is broken said to show `row`'s holes: only when it is the one land drawn, prints
    that very pitch and hole and nothing else that places a hole, and the footprint's pads are that many holes in a straight line
    at that pitch. It draws no copper: the ring round each hole is ours, as drawing_check._holes_only says. (What else
    it prints is of kind "other": from a hole to the body's edge.)"""
    lands = drawings.get("lands") or []
    if not row or len(lands) != 1 or not lands[0].get("generic") or lands[0].get("for_part") != "yes" or lands[0].get("unit") != "mm":
        return drawings
    dims = lands[0].get("dims") or []
    said = lambda kind: {d.get("value") for d in dims if d.get("kind") == kind}
    if said("pitch") != {row["pitch"]} or said("hole") != {row["hole"]} or \
            lands[0].get("pads_drawn") or lands[0].get("pad_shape") != "unclear" or \
            any(d.get("kind") not in ("pitch", "hole", "other", "body") and not (d.get("kind") == "row_length" and d.get("value") is None)
                for d in dims):
        return drawings
    xs, ys = (sorted(p["c"][a] for p in pads) for a in (0, 1))
    along, across = (xs, ys) if xs[-1] - xs[0] >= ys[-1] - ys[0] else (ys, xs)
    if len(pads) != row["positions"] or across[-1] - across[0] > .01 or any(p["ep"] or not all(
            abs(h - row["hole"]) <= .005 for h in p["hole"]) for p in pads) or \
            any(abs(b - a - row["pitch"]) > .01 for a, b in zip(along, along[1:])):
        return drawings
    return dict(drawings, lands=[dict(lands[0], generic=False, pads_drawn=len(pads), pad_shape="plain")])


def settled(drawings, data, mpn, pads):
    """The look's answer with what the PDF's text settles of it (above). A PDF that cannot be read settles nothing."""
    if drawings.get("status") != "read" or not data or not mpn or not (drawings.get("lands") or ()):
        return drawings
    from . import package_text as PX
    try:
        texts = PX.page_texts(data)[0]
        return by_row(by_code(drawings, package_code(texts, mpn)), hole_row(texts, mpn), pads)
    except Exception:                                  # noqa: BLE001 -- says nothing: the part is held as it was
        return drawings
