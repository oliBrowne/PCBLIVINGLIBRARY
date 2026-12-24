"""What the datasheet's own text says of its drawings, where the look at the drawings (drawing_read) could not tell.

The look copies what is drawn and prints "for_part": "unclear" when the picture itself
does not say which of two packages is this part's. Another page often does, in a table whose cells code
can read. Only tables of these forms are read, each with every cell needed; anything else says nothing (and the part is held
as before):

  package_code   the orderable parts' table: a row that begins with this very part number and gives 'NAME (CODE) | 8'
                 ('LM75AIMM/NOPB ... VSSOP (DGK) | 8'). The drawings are titled by that code and the count: DGK0008A.

It does not read the pads: it changes only whose a drawing is said to be, and drawing_check compares the pads with that drawing's numbers as ever."""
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


def settled(drawings, data, mpn):
    """The look's answer with what the PDF's text settles of it (above). A PDF that cannot be read settles nothing."""
    if drawings.get("status") != "read" or not data or not mpn or not (drawings.get("lands") or ()):
        return drawings
    from . import package_text as PX
    try:
        texts = PX.page_texts(data)[0]
        return by_code(drawings, package_code(texts, mpn))
    except Exception:                                  # noqa: BLE001 -- says nothing: the part is held as it was
        return drawings
